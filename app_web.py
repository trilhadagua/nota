"""Gerador Automático Danfe: lê o PDF da NF-e e monta a notificação de envio."""
import base64
import glob
import hashlib
import os
import re
import urllib.parse

import pdfplumber
import streamlit as st

DIRETORIO = os.path.dirname(os.path.abspath(__file__))

# ----------------------------------------------------------------------------
# Transportadoras conhecidas: (regex no nome, nome padrão, link de rastreio)
# ----------------------------------------------------------------------------
TRANSPORTADORAS = [
    (r"RODONAVES", "RODONAVES TRANSPORTES E ENCOMENDAS LTDA",
     "https://www.rodonaves.com.br/rastreio-de-mercadoria"),
    (r"BRASPRESS", "BRASPRESS TRANSPORTES URGENTES LTDA",
     "https://www.braspress.com/rastreie-sua-encomenda/"),
    (r"GOLLOG|\bGOL\b", "GOL LINHAS AEREAS SA (GOLLOG)",
     "https://www.gollog.com.br/"),
    (r"\bAZUL\b", "AZUL CARGO EXPRESS",
     "https://www.azulcargo.com.br/"),
    (r"LATAM|\bTAM\s+LINHAS", "LATAM CARGO (TAM LINHAS AEREAS S/A)",
     "https://www.latamcargo.com/"),
    (r"S[ÃA]O\s+MIGUEL", "EXPRESSO SÃO MIGUEL",
     "https://portaldocliente.expressosaomiguel.com.br/track"),
]

CLIENTES_FIXOS = {
    "HOTEL BOURBON": "HOTEL BOURBON DE FOZ DO IGUACU LTDA",
    "LEVE CURITIBA": "LEVE CURITIBA COM VOCE LTDA",
    "NORONHA.COM": "NORONHA.COM COMERCIO DE SOUVENIRS LTDA",
}

SEM_FRETE = "A DEFINIR / RETIRA (SEM FRETE)"
RE_CNPJ = r"\d{2}\.?\d{3}\.?\d{3}/\d{4}-?\d{2}"
RE_CPF = r"\d{3}\.\d{3}\.\d{3}-\d{2}"
RE_DATA = r"\b\d{2}/\d{2}/\d{4}\b"
MAX_OBS = 500


def link_rastreamento_transportadora(nome):
    """Retorna o portal de rastreio da transportadora ('' quando não se aplica)."""
    nome = re.sub(r"\s+", " ", (nome or "").upper()).strip()
    if not nome or "A DEFINIR" in nome or "RETIRA" in nome or "SEM FRETE" in nome:
        return ""
    for padrao, _, url in TRANSPORTADORAS:
        if re.search(padrao, nome):
            return url
    return "https://www.google.com/search?q=" + urllib.parse.quote(f"rastreamento {nome}")


# ----------------------------------------------------------------------------
# Extração dos dados do DANFE (funções puras, sem Streamlit)
# ----------------------------------------------------------------------------
def ler_texto_pdf(arquivo):
    """Lê o texto de todas as páginas (caminho ou arquivo em memória)."""
    with pdfplumber.open(arquivo) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def _extrair_cliente(texto_upper, linhas):
    detectado = ""
    inicio = 0
    for i, l in enumerate(linhas):
        if "DESTINAT" in l and "REMETENTE" in l:
            inicio = i
            break
    for i in range(inicio, len(linhas)):
        if re.search(r"NOME\s*/\s*RAZ[ÃA]O", linhas[i]):
            if i + 1 < len(linhas):
                cand = linhas[i + 1]
                # A linha de valores traz também CNPJ/CPF e data de emissão.
                cand = re.split(rf"\s*(?:{RE_CNPJ}|{RE_CPF})", cand)[0]
                cand = re.sub(rf"\s*{RE_DATA}.*$", "", cand).strip()
                if cand and not cand.startswith(("ENDEREÇO", "ENDERECO", "CNPJ", "DADOS DOS")):
                    detectado = cand
            break

    base = detectado or texto_upper
    for chave, nome in CLIENTES_FIXOS.items():
        if chave in base:
            return nome
    return detectado or "Não identificado"


def _extrair_data(texto_upper):
    m = re.search(r"DATA\s*(?:DA\s*)?EMISS[AÃ]O", texto_upper)
    if m:
        d = re.search(RE_DATA, texto_upper[m.end():m.end() + 400])
        if d:
            return d.group(0)
    datas = re.findall(RE_DATA, texto_upper)
    return datas[0] if datas else ""


def _extrair_nfe(texto):
    # 1) Chave de acesso (44 dígitos): posições 26-34 são o número da nota.
    m = re.search(r"\b(\d{4}(?:\s\d{4}){10})\b", texto)
    if m:
        chave = re.sub(r"\D", "", m.group(1))
        if len(chave) == 44 and chave[25:34].lstrip("0"):
            return chave[25:34].lstrip("0")
    # 2) "Nº 000.015.896"
    up = texto.upper()
    m = re.search(r"\bN[º°ª.]*\s*(\d{3}\.\d{3}\.\d{3})\b", up)
    if m:
        return m.group(1).replace(".", "").lstrip("0")
    return ""


def _extrair_pedido(texto_upper, obs):
    # Primeiro nas observações; "Ped Cli" (pedido do cliente) não é capturado.
    peds = re.findall(r"\bPED\s*[:.]+\s*(\d+)\b", obs.upper())
    if peds:
        return ", ".join(dict.fromkeys(peds))
    m = re.search(r"\bPED\s*[:.]+\s*(\d+)\b", texto_upper)
    if not m:
        m = re.search(r"\bPEDIDO\s*(?:N[º°.]?\s*)?[:.]?\s*(\d+)\b", texto_upper)
    return m.group(1) if m else ""


def _extrair_obs(texto):
    m = re.search(r"DADOS\s+ADICIONAIS", texto, re.I)
    if not m:
        return ""
    bloco = texto[m.end():]
    m2 = re.search(r"INFORMA[CÇ][OÕ]ES\s+COMPLEMENTARES", bloco, re.I)
    if m2:
        bloco = bloco[m2.end():]
    bloco = re.sub(r"RESERVADO\s+AO\s+FISCO", " ", bloco, flags=re.I)
    bloco = re.sub(r"\s+", " ", bloco).strip(" :;|")
    if not bloco or re.fullmatch(r"[\W_]*", bloco):
        return ""
    return bloco if len(bloco) <= MAX_OBS else bloco[:MAX_OBS].rstrip() + "…"


def _extrair_transportadora(bloco):
    if not bloco:
        return ""
    for padrao, nome, _ in TRANSPORTADORAS:
        if re.search(padrao, bloco):
            return nome
    if re.search(r"\b9\s*-\s*SEM\s+FRETE|\bO\s+MESMO\b", bloco):
        return SEM_FRETE
    # Fallback: linha de dados logo abaixo do cabeçalho "NOME / RAZÃO SOCIAL".
    linhas = [l.strip() for l in bloco.splitlines() if l.strip()]
    for i, l in enumerate(linhas):
        if re.search(r"NOME\s*/\s*RAZ[ÃA]O", l) and i + 1 < len(linhas):
            cand = re.split(
                r"\s+(?:[0-4]\s*[-–]\s*)?(?:REMETENTE|DESTINAT[ÁA]RIO|EMITENTE|TERCEIROS)\b",
                linhas[i + 1])[0]
            cand = re.sub(rf"\s+{RE_CNPJ}.*$", "", cand).strip(" -")
            if cand and not re.match(r"^[0-9]\s*[-–]", cand) and not re.fullmatch(r"[\d.,\s]+", cand):
                return cand
            break
    return ""


def _extrair_volumes(bloco):
    if not bloco:
        return ""
    linhas = [l.strip() for l in bloco.splitlines() if l.strip()]
    for i, l in enumerate(linhas):
        if re.search(r"\bQUANTIDADE\b", l) and re.search(r"\bESP[EÉ]CIE\b", l) and i + 1 < len(linhas):
            dados = linhas[i + 1]
            m = re.search(r"^\s*(\d+)\s+([A-ZÀ-Ü][A-ZÀ-Ü /-]*)", dados)
            if m:
                return f"{m.group(1)} {m.group(2).strip()}"
            m = re.search(r"^\s*(\d+)\b", dados)
            return m.group(1) if m else ""
    return ""


def _extrair_qtd_total(texto_upper):
    achados = re.findall(r"\b(?:QTD|QUANTIDADE)\s*TOTAL\s*:?\s*([\d.,]+)", texto_upper)
    if not achados:
        return ""
    bruto = achados[-1].strip(".,")
    try:
        valor = float(bruto.replace(".", "").replace(",", "."))
        return str(int(valor)) if valor == int(valor) else bruto
    except ValueError:
        return bruto


def extrair_dados_danfe(texto):
    """Recebe o texto do DANFE e devolve um dicionário com os campos."""
    texto_upper = texto.upper()
    linhas = [l.strip().upper() for l in texto.split("\n") if l.strip()]

    m = re.search(r"TRANSPORTADOR\s*/\s*VOLUMES\s+TRANSPORTADOS([\s\S]+?)(?=DADOS\s+DOS\s+PRODUTOS)",
                  texto_upper)
    bloco = m.group(1) if m else ""
    obs = _extrair_obs(texto)

    return {
        "cliente": _extrair_cliente(texto_upper, linhas),
        "pedido": _extrair_pedido(texto_upper, obs),
        "data_envio": _extrair_data(texto_upper),
        "transportadora": _extrair_transportadora(bloco),
        "nfe": _extrair_nfe(texto),
        "volumes": _extrair_volumes(bloco),
        "qtd_total": _extrair_qtd_total(texto_upper),
        "obs": obs,
    }


# ----------------------------------------------------------------------------
# Mensagem e telefone
# ----------------------------------------------------------------------------
def normalizar_telefone(tel):
    digitos = re.sub(r"\D", "", tel or "")
    if len(digitos) in (10, 11):  # DDD + número, sem o código do país
        digitos = "55" + digitos
    return digitos


def montar_mensagem(setor, d):
    linhas = [
        "*⚡ NOTIFICAÇÃO AUTOMÁTICA DE ENVIO*",
        f"📣 *Setor:* {setor}",
        "",
        f"👤 *Cliente:* {d['cliente']}",
        f"📦 *Pedido:* {d['pedido']}",
        f"📅 *Data de Envio:* {d['data_envio']}",
        f"🚛 *Transportador:* {d['transportadora']}",
        f"🧾 *NF-e Nº:* {d['nfe']}",
        f"🔎 *Rastreamento:* {d['rastreio'].strip() or 'A definir'}",
    ]
    if d["link"].strip():
        linhas.append(f"🌐 *Link Rastreio:* {d['link'].strip()}")
    linhas += [
        f"📍 *Previsão de Entrega:* {d['previsao'].strip() or 'Não informada'}",
        f"📦 *Volumes:* {d['volumes']}",
        f"📊 *Quantidade Total:* {d['qtd_total']}",
        f"⚠️ *Observações:* {d['obs']}",
    ]
    return "\n".join(linhas)


# ----------------------------------------------------------------------------
# Interface
# ----------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def carregar_logo():
    """Procura freteTrilha.* na pasta do app (aceita prefixo no nome)."""
    mimes = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
    for caminho in sorted(glob.glob(os.path.join(DIRETORIO, "*freteTrilha.*"))):
        ext = os.path.splitext(caminho)[1].lower()
        if ext in mimes:
            with open(caminho, "rb") as f:
                return base64.b64encode(f.read()).decode("utf-8"), mimes[ext]
    return "", ""


CAMPOS_PDF = {
    "cliente": "txt_cliente", "pedido": "txt_pedido", "data_envio": "txt_data_envio",
    "transportadora": "txt_transportadora", "nfe": "txt_nfe", "volumes": "txt_volumes",
    "qtd_total": "txt_qtd_total", "obs": "txt_obs",
}


def atualizar_link_rastreamento():
    st.session_state.txt_link_rastreio = link_rastreamento_transportadora(
        st.session_state.get("txt_transportadora", ""))


def main():
    st.set_page_config(page_title="Gerador Automático Danfe", page_icon="🚚", layout="centered")
    st.html("""<style>
        .stAppHeader { display: none; }
        .stMainBlockContainer { padding-top: 1rem !important; padding-bottom: 1rem !important; }
    </style>""")

    logo, mime = carregar_logo()
    if logo:
        st.html(f"""
        <div style="display:flex;align-items:center;gap:20px;flex-wrap:wrap;margin-bottom:20px;">
            <img src="data:{mime};base64,{logo}" style="max-width:140px;width:100%;height:auto;object-fit:contain;">
            <h1 style="margin:0;font-size:clamp(1.8rem,4vw,2.5rem);font-weight:700;">Gerador Automático Danfe</h1>
        </div>""")
    else:
        st.warning("⚠️ Arquivo 'freteTrilha.jpg' não encontrado na pasta do aplicativo.")
        st.title("Gerador Automático Danfe")

    st.markdown("Confira os dados extraídos do PDF, preencha os campos manuais e dispare a notificação para o setor.")

    for chave in list(CAMPOS_PDF.values()) + ["txt_link_rastreio", "txt_rastreio",
                                              "txt_previsao", "arquivo_processado"]:
        st.session_state.setdefault(chave, "")

    st.markdown("### 🏢 Destinatário da Notificação")
    setor = st.selectbox(
        "Selecione o setor interno/grupo que vai receber o alerta:",
        ["Expedição / Armazém 📦", "Logística / Transportadoras 🚛",
         "Comercial / Vendas 💰", "Faturamento / Fiscal 🧾"])
    st.markdown("---")

    arquivo_pdf = st.file_uploader("📂 Arraste ou selecione o PDF da NF-e", type=["pdf"])

    if arquivo_pdf is not None:
        # Assinatura pelo conteúdo: PDFs diferentes com o mesmo nome são reprocessados.
        assinatura = hashlib.md5(arquivo_pdf.getvalue()).hexdigest()
        if st.session_state.arquivo_processado != assinatura:
            dados = None
            try:
                texto = ler_texto_pdf(arquivo_pdf)
                if not texto.strip():
                    st.warning("⚠️ Este PDF não tem texto selecionável (parece escaneado). "
                               "Use o PDF original gerado pelo sistema.")
                else:
                    dados = extrair_dados_danfe(texto)
            except Exception as e:
                st.error(f"Erro ao processar o PDF: {e}")
            if dados is not None:
                for campo, chave in CAMPOS_PDF.items():
                    st.session_state[chave] = dados[campo]
                st.session_state.txt_link_rastreio = link_rastreamento_transportadora(dados["transportadora"])
                st.session_state.txt_rastreio = ""   # campos manuais não vazam para a próxima nota
                st.session_state.txt_previsao = ""
                st.session_state.arquivo_processado = assinatura
                st.rerun()

    st.markdown("### 📋 Conferência e Edição dos Dados")
    st.text_input("👤 Cliente (Nome Razão Social):", key="txt_cliente")
    st.text_input("📦 Pedido:", key="txt_pedido")
    st.text_input("📅 Data de Envio (Emissão da NF):", key="txt_data_envio")
    st.text_input("🚛 Transportadora (detectada na nota; você pode alterar):",
                  key="txt_transportadora", on_change=atualizar_link_rastreamento)
    st.text_input("🔎 Rastreamento (Manual):", key="txt_rastreio")
    st.text_input("📍 Previsão de Entrega (Manual):", key="txt_previsao")
    st.text_input("🌐 Link de Rastreamento (Dinâmico):", key="txt_link_rastreio")
    st.text_input("🧾 NF-e Nº:", key="txt_nfe")
    st.text_input("📦 Volumes Caixas:", key="txt_volumes")
    st.text_input("📊 Quantidade Total de Itens:", key="txt_qtd_total")
    st.text_area("⚠️ Observações (Dados Adicionais):", key="txt_obs", height=100)

    ss = st.session_state
    mensagem = montar_mensagem(setor, {
        "cliente": ss.txt_cliente, "pedido": ss.txt_pedido, "data_envio": ss.txt_data_envio,
        "transportadora": ss.txt_transportadora, "nfe": ss.txt_nfe, "rastreio": ss.txt_rastreio,
        "link": ss.txt_link_rastreio, "previsao": ss.txt_previsao, "volumes": ss.txt_volumes,
        "qtd_total": ss.txt_qtd_total, "obs": ss.txt_obs,
    })

    st.markdown("---")
    st.markdown("### 🚀 Ação de Disparo")
    telefone = st.text_input("📱 Número do celular destino (Opcional - Ex: 5545999999999):", value="")

    texto_url = urllib.parse.quote(mensagem)
    tel = normalizar_telefone(telefone)
    if tel:
        link_whatsapp = f"https://api.whatsapp.com/send?phone={tel}&text={texto_url}"
    else:
        link_whatsapp = f"https://api.whatsapp.com/send?text={texto_url}"

    st.link_button("🟢 Enviar via WhatsApp Web/App", link_whatsapp, type="primary", use_container_width=True)
    st.markdown("#### Pré-visualização do texto da notificação:")
    st.code(mensagem, language="text")


if __name__ == "__main__":
    main()
