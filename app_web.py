import streamlit as st
import pdfplumber
import re
import urllib.parse
import base64
import os

# 1. Configuração da Página (Sempre a primeira função do Streamlit a ser chamada)
st.set_page_config(
    page_title="Gerador Automático Danfe",
    page_icon="🚚",
    layout="centered"
)

# Remove as margens e o preenchimento padrão do topo da página do Streamlit
st.html(
    """
    <style>
        .stAppHeader {
            display: none;
        }
        .stMainBlockContainer {
            padding-top: 1rem !important;
            padding-bottom: 1rem !important;
        }
    </style>
    """
)

# 2. Descobre a pasta exata onde o arquivo do app está salvo
diretorio_atual = os.path.dirname(os.path.abspath(__file__))
caminho_do_logo = os.path.join(diretorio_atual, "fretetrilhawebp.webp")

# --- PROCESSAMENTO SEGURO DA IMAGEM EM BASE64 ---
logo_base64 = ""
if os.path.exists(caminho_do_logo):
    with open(caminho_do_logo, "rb") as image_file:
        logo_base64 = base64.b64encode(image_file.read()).decode("utf-8")

# --- LOGO E TÍTULO RESPONSIVO NO CORPO DA PÁGINA ---
if logo_base64:
    st.html(
        f"""
        <div style="
            display: flex;
            align-items: center;
            gap: 20px;
            flex-wrap: wrap;
            margin-bottom: 20px;
        ">
            <img src="data:image/webp;base64,{logo_base64}" style="
                max-width: 120px;
                width: 100%;
                height: auto;
                object-fit: contain;
            ">
            <h1 style="
                margin: 0;
                font-size: clamp(1.8rem, 4vw, 2.5rem);
                font-weight: 700;
            ">Gerador Automático Danfe</h1>
        </div>
        """
    )
else:
    st.warning("⚠️ Arquivo 'fretetrilhawebp.webp' não encontrado na pasta do aplicativo.")
    st.title("Gerador Automático Danfe")

st.markdown("Confira os dados extraídos do PDF, preencha os campos manuais.")

# Inicializa as variáveis no session_state para manter a reatividade correta
if "txt_cliente" not in st.session_state: st.session_state.txt_cliente = ""
if "txt_pedido" not in st.session_state: st.session_state.txt_pedido = ""
if "txt_data_envio" not in st.session_state: st.session_state.txt_data_envio = ""
if "txt_transportadora" not in st.session_state: st.session_state.txt_transportadora = ""
if "txt_link_rastreio" not in st.session_state: st.session_state.txt_link_rastreio = "https://www.google.com"
if "txt_nfe" not in st.session_state: st.session_state.txt_nfe = ""
if "txt_volumes" not in st.session_state: st.session_state.txt_volumes = ""
if "txt_qtd_total" not in st.session_state: st.session_state.txt_qtd_total = ""
if "txt_obs" not in st.session_state: st.session_state.txt_obs = ""
if "arquivo_processado" not in st.session_state: st.session_state.arquivo_processado = ""

# --- CONFIGURAÇÃO DE SETORES ---
st.markdown("### 🏢 Destinatário da Notificação")
destino_grupo = st.selectbox(
    "Selecione o setor interno/grupo que vai receber o alerta:",
    ["Expedição / Armazém 📦", "Logística / Transportadoras 🚛", "Comercial / Vendas 💰", "Faturamento / Fiscal 🧾"]
)

st.markdown("---")

# 2. UPLOAD DO ARQUIVO PDF
arquivo_pdf = st.file_uploader("📂 Arraste ou selecione o PDF da NF-e", type=["pdf"])

# Lógica de processamento reativo ao mudar o arquivo
if arquivo_pdf is not None:
    if st.session_state.arquivo_processado != arquivo_pdf.name:
        try:
            with pdfplumber.open(arquivo_pdf) as pdf:
                texto = pdf.pages[0].extract_text() if pdf.pages else ""
                texto_upper = texto.upper()

                # Criamos uma lista limpa de linhas em maiúsculo
                linhas = [l.strip().upper() for l in texto.split('\n') if l.strip()]

                # --- 1. CAPTURA DO CLIENTE ---
                cliente_detectado = ""
                for idx, linha in enumerate(linhas):
                    if "NOME" in linha and ("RAZAD" in linha or "RAZÃO" in linha or "RAZAO" in linha):
                        if idx + 1 < len(linhas):
                            prox = linhas[idx + 1].strip()
                            if prox not in ["ENDEREÇO", "ENDERECO", "DADOS DOS PRODUTOS/SERVIÇOS"]:
                                cliente_detectado = prox
                        break

                if "HOTEL BOURBON" in texto_upper:
                    st.session_state.txt_cliente = "HOTEL BOURBON DE FOZ DO IGUACU LTDA"
                elif "LEVE CURITIBA" in texto_upper:
                    st.session_state.txt_cliente = "LEVE CURITIBA COM VOCE LTDA"
                elif "NORONHA.COM" in texto_upper:
                    st.session_state.txt_cliente = "NORONHA.COM COMERCIO DE SOUVENIRS LTDA"
                elif cliente_detectado:
                    st.session_state.txt_cliente = cliente_detectado
                else:
                    st.session_state.txt_cliente = "Não identificado"

                # --- 2. CAPTURA DO PEDIDO ---
                match_ped = re.search(r'PED:\s*(\d+)', texto_upper)
                if match_ped:
                    st.session_state.txt_pedido = match_ped.group(1).strip()
                else:
                    match_ped_alt = re.search(r'PEDID[OO]:?\s*(\d+)', texto_upper)
                    st.session_state.txt_pedido = match_ped_alt.group(1).strip() if match_ped_alt else ""

                # --- 3. CAPTURA DA DATA DE EMISSÃO (Suporta layout antigo e novo) ---
                match_data = re.search(r'DATA\s*(?:DA\s*)?EMISS[AÃ]O\s*\n?\s*([\d/]+)', texto_upper)
                if match_data:
                    st.session_state.txt_data_envio = match_data.group(1).strip()
                else:
                    datas = re.findall(r'\b\d{2}/\d{2}/\d{4}\b', texto_upper)
                    st.session_state.txt_data_envio = datas[0] if datas else ""

                # --- 4. CAPTURA DA TRANSPORTADORA ---
                bloco_transporte = ""
                match_bloco = re.search(r'TRANSPORTADOR/VOLUMES TRANSPORTADOS([\s\S]+?)(?=DADOS DOS PRODUTOS)', texto_upper)
                if match_bloco:
                    bloco_transporte = match_bloco.group(1)

                transp_detectada = ""
                if bloco_transporte:
                    linhas_transp = [l.strip() for l in bloco_transporte.split('\n') if l.strip()]
                    for i, l in enumerate(linhas_transp):
                        if "FRETE POR CONTA" in l and i + 1 < len(linhas_transp):
                            cand = linhas_transp[i + 1]
                            if not cand.startswith(("0-", "1-", "2-", "3-", "4-", "9-")) and cand not in ["CÓDIGO ANTT", "PLACA DO VEÍCULO", "MARCA"]:
                                transp_detectada = cand
                                break
                        elif ("RAZÃO SOCIAL" in l or "RAZAO SOCIAL" in l) and i + 1 < len(linhas_transp):
                            cand = linhas_transp[i + 1]
                            if not any(x in cand for x in ["BASE DE CÁLCULO", "VALOR DO", "ENDEREÇO", "FRETE POR CONTA", "CÓDIGO ANTT"]):
                                transp_detectada = cand
                                break

                if not transp_detectada:
                    for idx, linha in enumerate(linhas):
                        if ("RAZÃO" in linha or "RAZAD" in linha or "RAZAO" in linha or "NGME" in linha) and idx > 15:
                            if "TRANSPORTADOR" in linhas[idx-1] or "TRANSPORTADOR" in linhas[idx-2] or idx > 35:
                                if idx + 1 < len(linhas):
                                    cand = linhas[idx + 1].strip()
                                    if cand not in ["ENDEREÇO", "ENDERECO", "FRETE POR CONTA", "DADOS DOS PRODUTOS/SERVIÇOS"]:
                                        transp_detectada = cand
                                break

                transp_upper = transp_detectada.upper()
                if "RODONAVES" in transp_upper:
                    st.session_state.txt_transportadora = "RODONAVES TRANSPORTES E ENCOMENDAS LTDA"
                elif "GOL" in transp_upper or "GOLLOG" in transp_upper:
                    st.session_state.txt_transportadora = "GOL LINHAS AEREAS SA (GOLLOG)"
                elif "BRASPRESS" in transp_upper:
                    st.session_state.txt_transportadora = "BRASPRESS TRANSPORTES URGENTES LTDA"
                elif "AZUL" in transp_upper:
                    st.session_state.txt_transportadora = "AZUL CARGO EXPRESS"
                elif "LATAM" in transp_upper:
                    st.session_state.txt_transportadora = "LATAM CARGO BRASIL"
                elif "TAM" in transp_upper:
                    st.session_state.txt_transportadora = "TAM LINHAS AEREAS"
                elif "MIGUEL" in transp_upper:
                    st.session_state.txt_transportadora = "EXPRESSO SÃO MIGUEL"
                elif "9- SEM FRETE" in bloco_transporte or "9 - SEM FRETE" in bloco_transporte or "O MESMO" in transp_upper or transp_detectada == "":
                    st.session_state.txt_transportadora = "A DEFINIR / RETIRA (O MESMO)"
                else:
                    st.session_state.txt_transportadora = transp_detectada

                # --- MAPEAMENTO SEGURO DO LINK BASEADO APENAS NO CAMPO DA TRANSPORTADORA ---
                nome_transp_check = st.session_state.txt_transportadora.upper()
                if "RODONAVES" in nome_transp_check:
                    st.session_state.txt_link_rastreio = "https://www.rodonaves.com.br/rastreio-de-mercadoria"
                elif "GOL" in nome_transp_check:
                    st.session_state.txt_link_rastreio = "https://servicos.gollog.com.br/app/site/tracking"
                elif "BRASPRESS" in nome_transp_check:
                    st.session_state.txt_link_rastreio = "https://www.braspress.com/rastreie-sua-encomenda/"
                elif "AZUL" in nome_transp_check:
                    st.session_state.txt_link_rastreio = "https://www.azulcargo.com.br/"
                elif "LATAM" in nome_transp_check:
                    st.session_state.txt_link_rastreio = "https://www.latamcargo.com/pt/trackshipment"
                elif "TAM" in nome_transp_check:
                    st.session_state.txt_link_rastreio = "https://www.latamcargo.com/pt/trackshipment"
                elif "MIGUEL" in nome_transp_check:
                    st.session_state.txt_link_rastreio = "https://portaldocliente.expressosaomiguel.com.br/rastrear-mercadoria"
                elif "A DEFINIR" in nome_transp_check:
                    st.session_state.txt_link_rastreio = "https://trilhadagua.com.br/"
                elif "MB" in nome_transp_check:
                    st.session_state.txt_link_rastreio = "https://trilhadagua.com.br/"
                else:
                    termo_busca = urllib.parse.quote(f"rastreamento {st.session_state.txt_transportadora}")
                    st.session_state.txt_link_rastreio = f"https://www.google.com/search?q={termo_busca}"

                # --- 5. CAPTURA DO NÚMERO DA NF-E (Suporta formato com pontos e zeros à esquerda) ---
                match_nfe = re.search(r'\bN[°ºª.]?\s*(\d{1,3}(?:\.\d{3})*|\d+)\b', texto_upper)
                if match_nfe:
                    st.session_state.txt_nfe = match_nfe.group(1).replace('.', '').lstrip('0')
                else:
                    st.session_state.txt_nfe = ""

                # --- 6. CAPTURA DOS VOLUMES CAIXAS ---
                volumes_val = ""
                if bloco_transporte:
                    match_vol = re.search(r'QUANTIDADE[^\d\n]*\n\s*(\d+)', bloco_transporte)
                    if match_vol:
                        volumes_val = match_vol.group(1).strip()

                if not volumes_val:
                    idx_transp = -1
                    for i, linha in enumerate(linhas):
                        if "TRANSPORTADOR" in linha:
                            idx_transp = i
                            break

                    if idx_transp != -1:
                        for j in range(idx_transp + 1, min(idx_transp + 16, len(linhas))):
                            if "QUANTIDADE" in linhas[j]:
                                bloco_busca = " ".join(linhas[j:j+4]).split("DADOS DOS PRODUTOS")[0]
                                match_num = re.search(r'QUANTIDADE.*?([\d.,]+)', bloco_busca)
                                if match_num:
                                    volumes_val = match_num.group(1).strip()
                                    break

                if not volumes_val:
                    match_vol_alt = re.search(r'QUANTIDADE\s+([\d.,]+)', texto_upper.split("DADOS DOS PRODUTOS")[0])
                    if match_vol_alt:
                        volumes_val = match_vol_alt.group(1).strip()

                if volumes_val:
                    if volumes_val.endswith('.00') or volumes_val.endswith(',00'):
                        volumes_val = volumes_val[:-3]
                    st.session_state.txt_volumes = f"{volumes_val} CAIXAS"
                else:
                    st.session_state.txt_volumes = ""

                # --- 7. CAPTURA DA QUANTIDADE TOTAL DA NOTA (Suporta "Qtd Total:" e "QUANTIDADE TOTAL") ---
                qtd_total_val = ""
                match_qtd_flex = re.search(r'(?:QUANTIDADE|QTD)\s*TOTAL\s*:?\s*\n?\s*([\d.,]+)', texto_upper)
                if match_qtd_flex:
                    qtd_total_val = match_qtd_flex.group(1).strip()
                else:
                    for idx, linha in enumerate(linhas):
                        if "QUANTIDADE TOTAL" in linha or "QTD TOTAL" in linha:
                            if idx + 1 < len(linhas):
                                proxima_linha = linhas[idx + 1].strip()
                                if re.match(r'^[\d.,]+$', proxima_linha):
                                    qtd_total_val = proxima_linha
                                    break

                if qtd_total_val:
                    if qtd_total_val.endswith('.00') or qtd_total_val.endswith(',00'):
                        qtd_total_val = qtd_total_val[:-3]
                    st.session_state.txt_qtd_total = qtd_total_val
                else:
                    st.session_state.txt_qtd_total = ""

                # --- 8. CAPTURA DAS OBSERVAÇÕES (DADOS ADICIONAIS) ---
                match_obs = re.search(r'INFORMA[CÇ][OÕ]ES\s+COMPLEMENTARES\s*([\s\S]+?)(?=RESERVADO|DADOS\s+DO\s+PRODUTO|(?:QUANTIDADE|QTD)\s*TOTAL|$)', texto_upper)
                if match_obs:
                    st.session_state.txt_obs = re.sub(r'\s+', ' ', match_obs.group(1).replace('\n', ' ')).strip()
                else:
                    st.session_state.txt_obs = ""

                st.session_state.arquivo_processado = arquivo_pdf.name
                st.rerun()
        except Exception as e:
            st.error(f"Erro ao processar o PDF: {e}")

# --- CAMPOS TOTALMENTE EDITÁVEIS NA TELA ---
st.markdown("### 📋 Conferência e Edição dos Dados")

ent_cliente = st.text_input("👤 Cliente (Nome Razão Social):", key="txt_cliente")
ent_pedido = st.text_input("📦 Pedido:", key="txt_pedido")
ent_data_envio = st.text_input("📅 Data de Envio (Emissão da NF):", key="txt_data_envio")
ent_transportadora = st.text_input("🚛 Transportadora:", key="txt_transportadora")

# Campos Manuais Liberados
ent_rastreio = st.text_input("🔎 Rastreamento (Manual):", value="")
ent_previsao = st.text_input("📍 Previsão de Entrega (Manual):", value="")
ent_link_rastreio = st.text_input("🌐 Link de Rastreamento (Dinâmico):", key="txt_link_rastreio")

ent_nfe = st.text_input("🧾 NF-e Nº:", key="txt_nfe")
ent_volumes = st.text_input("📦 Volumes Caixas:", key="txt_volumes")
ent_qtd_total = st.text_input("📊 Quantidade Total de Itens:", key="txt_qtd_total")
ent_obs = st.text_input("⚠️ Observações (Dados Adicionais):", key="txt_obs")

# --- MONTAGEM DA MENSAGEM FINAL ---
mensagem = (
    f"*⚡ NOTIFICAÇÃO AUTOMÁTICA DE ENVIO*\n\n"
    f"👤 *Cliente:* {ent_cliente}\n"
    f"📦 *Pedido:* {ent_pedido}\n"
    f"📅 *Data de Envio:* {ent_data_envio}\n"
    f"🚛 *Transportador:* {ent_transportadora}\n"
    f"🧾 *NF-e Nº:* {ent_nfe}\n"
    f"🔎 *Rastreamento:* {ent_rastreio.strip() or 'A definir'}\n"
    f"🌐 *Link Rastreio:* {ent_link_rastreio}\n"
    f"📍 *Previsão de Entrega:* {ent_previsao.strip() or 'Não informada'}\n"
    f"📦 *Volumes:* {ent_volumes}\n"
    f"📊 *Quantidade Total:* {ent_qtd_total}\n"
    f"⚠️ *Observações:* {ent_obs}"
)

st.markdown("---")
st.markdown("### 🚀 Ação de Disparo")

# Entrada opcional do telefone
telefone_destino = st.text_input("📱 Número do celular destino (Opcional - Ex: 5545999999999):", value="")

# Formata o link URL amigável para o WhatsApp
mensagem_codificada = urllib.parse.quote(mensagem)
if telefone_destino.strip():
    tel_limpo = re.sub(r'\D', '', telefone_destino)
    link_whatsapp = f"https://api.whatsapp.com/send?phone={tel_limpo}&text={mensagem_codificada}"
else:
    link_whatsapp = f"https://api.whatsapp.com/send?text={mensagem_codificada}"

# Botão Verde Estilizado
st.link_button("🟢 Enviar via WhatsApp Web/App", link_whatsapp, type="primary", use_container_width=True)

st.markdown("#### Pré-visualização do texto da notificação:")
st.code(mensagem, language="text")
