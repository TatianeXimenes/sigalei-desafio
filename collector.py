
# ============================================================
# COLETOR DE DIÁRIOS OFICIAIS
# Municípios: Macapá (AP) e Fortaleza (CE)
# ============================================================

# 1. IMPORTAÇÕES

import argparse
import hashlib
import logging
import subprocess
import sys
import time

from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote, quote
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from bs4 import BeautifulSoup
from pypdf import PdfReader


# 2. CONFIGURAÇÕES

# Diretório principal do projeto
BASE_DIR = Path(__file__).resolve().parent

# Diretórios de armazenamento
DATA_DIR = BASE_DIR / "data"
PDF_DIR = DATA_DIR / "pdfs"
PARQUET_DIR = DATA_DIR / "parquet"

# Diretórios específicos dos municípios
MACAPA_DIR = PDF_DIR / "macapa"
FORTALEZA_DIR = PDF_DIR / "fortaleza"

# Arquivo final
ARQUIVO_PARQUET = PARQUET_DIR / "diarios_oficiais.parquet"

# Fuso horário utilizado na coleta
FUSO_HORARIO = ZoneInfo("America/Sao_Paulo")

# URLs dos portais
URL_MACAPA = "https://macapa.ap.gov.br/diarios-oficiais/"
URL_FORTALEZA = "https://diariooficial.fortaleza.ce.gov.br/"

# Configurações HTTP
TIMEOUT = 30
MAX_TENTATIVAS = 3

# Cabeçalho das requisições
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 "
        "(compatible; DiarioOficialCollector/1.0)"
    )
}


# 3. INTERVALO DE COLETA

def definir_intervalo(inicio=None, fim=None):
    """
    Define o intervalo de publicação das edições.

    Quando nenhuma data é informada, considera os
    últimos 60 dias, incluindo a data de execução.
    """

    data_fim = (
        date.fromisoformat(fim)
        if fim else date.today()
    )

    data_inicio = (
        date.fromisoformat(inicio)
        if inicio else data_fim - timedelta(days=59)
    )

    if data_inicio > data_fim:
        raise ValueError(
            "A data inicial não pode ser posterior à data final."
        )

    return data_inicio, data_fim


# 4. INFORMAÇÕES DA EXECUÇÃO

def obter_data_coleta():
    """
    Retorna a data e hora da coleta com fuso horário.
    """

    return datetime.now(FUSO_HORARIO)

# 5. REQUISIÇÕES HTTP

def fazer_requisicao(url, metodo="GET", **kwargs):
    """
    Realiza uma requisição HTTP com timeout e tentativas.

    Args:
        url: endereço da requisição.
        metodo: método HTTP (GET ou POST).
        **kwargs: parâmetros adicionais da requisição.

    Returns:
        Resposta HTTP quando a requisição é bem-sucedida.

    Raises:
        RuntimeError: quando todas as tentativas falham.
    """

    for tentativa in range(1, MAX_TENTATIVAS + 1):

        try:
            resposta = requests.request(
                method=metodo,
                url=url,
                headers=HEADERS,
                timeout=TIMEOUT,
                **kwargs
            )

            resposta.raise_for_status()

            return resposta

        except requests.RequestException as erro:

            logging.warning(
                "Tentativa %s/%s falhou para %s: %s",
                tentativa,
                MAX_TENTATIVAS,
                url,
                erro
            )

            if tentativa == MAX_TENTATIVAS:
                raise RuntimeError(
                    f"Não foi possível acessar {url}"
                ) from erro


# 6. COLETA DE EDIÇÕES - FORTALEZA

URL_API_FORTALEZA = (
    "https://diariooficial.fortaleza.ce.gov.br/api"
)

def listar_edicoes_fortaleza(data_inicio=None, data_fim=None):
    """
    Consulta todas as páginas da API de Fortaleza
    e retorna as edições dentro do intervalo informado.

    Implementa novas tentativas em caso de timeout
    ou falha de conexão.
    """

    if data_inicio is None or data_fim is None:
        data_inicio, data_fim = definir_intervalo()

    sessao = requests.Session()

    # Verificar se a API exige CAPTCHA
    resposta_captcha = sessao.get(
        f"{URL_API_FORTALEZA}/captcha-required",
        headers=HEADERS,
        timeout=(15, 90)
    )

    resposta_captcha.raise_for_status()

    dados_captcha = resposta_captcha.json()

    captcha_obrigatorio = dados_captcha.get("required")
    intervalo_consulta = dados_captcha.get(
        "intervalSeconds",
        5.0
    )

    if captcha_obrigatorio:
        raise RuntimeError(
            "A API de Fortaleza exige CAPTCHA. "
            "A coleta foi interrompida para evitar "
            "resultados incompletos."
        )

    edicoes = []

    # Consultar cada ano abrangido pelo intervalo
    for ano in range(data_inicio.year, data_fim.year + 1):

        pagina = 1
        tamanho_pagina = 30

        while True:

            payload = {
                "ano": str(ano),
                "mes": "",
                "nrDom": "",
                "conteudo": "",
                "captcha": "",
                "page": pagina,
                "pageSize": tamanho_pagina
            }

            # Consultar API com novas tentativas
            resposta = None

            for tentativa in range(1, MAX_TENTATIVAS + 1):

                try:
                    resposta = sessao.post(
                        f"{URL_API_FORTALEZA}/search",
                        json=payload,
                        headers=HEADERS,
                        timeout=(15, 90)
                    )

                    break

                except (
                    requests.exceptions.Timeout,
                    requests.exceptions.ConnectionError
                ) as erro:

                    logging.warning(
                        "Falha na consulta de Fortaleza. "
                        "Tentativa %s/%s: %s",
                        tentativa,
                        MAX_TENTATIVAS,
                        erro
                    )

                    if tentativa == MAX_TENTATIVAS:
                        raise RuntimeError(
                            "A API de Fortaleza não respondeu "
                            f"após {MAX_TENTATIVAS} tentativas. "
                            f"Ano: {ano}, página: {pagina}."
                        ) from erro

                    espera = 5 * tentativa

                    logging.info(
                        "Nova tentativa em %s segundos.",
                        espera
                    )

                    time.sleep(espera)

            # Verificar se a API passou a exigir CAPTCHA
            if resposta.status_code == 400:

                try:
                    dados_erro = resposta.json()
                except ValueError:
                    dados_erro = {}

                if dados_erro.get("requiresCaptcha"):
                    raise RuntimeError(
                        "A API de Fortaleza passou a exigir "
                        "CAPTCHA. A coleta foi interrompida."
                    )

            resposta.raise_for_status()

            dados = resposta.json()

            lista = dados.get("list")

            if not isinstance(lista, dict):
                raise ValueError(
                    f"Resposta inesperada da API de Fortaleza: {ano}."
                )

            registros = lista.get("entries", [])
            paginacao = lista.get("pagination", {})

            if not registros:
                break

            for registro in registros:

                documento = registro.get("entry", registro)

                data_texto = documento.get("dataPublicacao")

                if not data_texto:
                    raise ValueError(
                        "Documento sem data de publicação: "
                        f"{documento.get('id')}"
                    )

                data_publicacao = datetime.fromisoformat(
                    data_texto
                ).date()

                if not data_inicio <= data_publicacao <= data_fim:
                    continue

                documento_id = documento.get("id")
                nome_arquivo = documento.get("name")
                numero = documento.get("nrDiarioOficial")

                if not documento_id or not nome_arquivo or not numero:
                    raise ValueError(
                        "Documento de Fortaleza com campos "
                        "obrigatórios ausentes."
                    )

                url_pdf = (
                    f"{URL_API_FORTALEZA}/nodes/"
                    f"{documento_id}/content"
                    f"?name={quote(nome_arquivo)}"
                )

                edicoes.append({
                    "municipio": "Fortaleza",
                    "numero_edicao": str(numero),
                    "data_publicacao": data_publicacao,
                    "url_original": url_pdf,
                    "nome_arquivo": nome_arquivo
                })

            logging.info(
                "Fortaleza %s — página %s: %s registros.",
                ano,
                pagina,
                len(registros)
            )

            if not paginacao.get("hasMoreItems", False):
                break

            # Respeitar o intervalo mínimo entre consultas
            espera = intervalo_consulta + 0.5

            logging.info(
                "Aguardando %.1f segundos antes da próxima página.",
                espera
            )

            time.sleep(espera)

            pagina += 1

    # Remover registros repetidos por município,
    # número da edição e data de publicação
    edicoes_unicas = {}

    for edicao in edicoes:

        chave = (
            edicao["municipio"],
            edicao["numero_edicao"],
            edicao["data_publicacao"]
        )

        edicoes_unicas[chave] = edicao

    resultado = list(edicoes_unicas.values())

    resultado.sort(
        key=lambda item: item["data_publicacao"],
        reverse=True
    )

    if not resultado:
        raise ValueError(
            "Nenhuma edição de Fortaleza encontrada no intervalo."
        )

    return resultado

# 7. COLETA DE EDIÇÕES - MACAPÁ

def listar_edicoes_macapa(data_inicio=None, data_fim=None):
    """
    Consulta as edições do Diário Oficial de Macapá
    por meio do componente Livewire do portal.

    Retorna somente os metadados das edições.
    Não realiza download dos PDFs.
    """

    import json
    import re

    if data_inicio is None or data_fim is None:
        data_inicio, data_fim = definir_intervalo()
    else:
        data_inicio = pd.to_datetime(data_inicio).date()
        data_fim = pd.to_datetime(data_fim).date()

    sessao = requests.Session()

    edicoes = []

    # Percorrer os meses abrangidos pelo intervalo
    mes_atual = date(data_inicio.year, data_inicio.month, 1)
    ultimo_mes = date(data_fim.year, data_fim.month, 1)

    while mes_atual <= ultimo_mes:

        mes = f"{mes_atual.month:02d}"

        # Acessar a página e obter o snapshot do Livewire
        resposta = sessao.get(
            URL_MACAPA,
            headers=HEADERS,
            timeout=TIMEOUT
        )
        resposta.raise_for_status()

        soup = BeautifulSoup(resposta.text, "html.parser")

        componente = soup.find(attrs={"wire:snapshot": True})

        if componente is None:
            raise ValueError(
                "Componente Livewire não encontrado no portal de Macapá."
            )

        snapshot = componente.get("wire:snapshot")

        # Solicitar ao Livewire a listagem do mês
        payload = {
            "components": [
                {
                    "snapshot": snapshot,
                    "updates": {},
                    "calls": [
                        {
                            "path": "",
                            "method": "setMonth",
                            "params": [mes]
                        }
                    ]
                }
            ]
        }

        resposta = sessao.post(
            urljoin(URL_MACAPA, "/livewire/update"),
            json=payload,
            headers={
                **HEADERS,
                "X-Livewire": "true",
                "Accept": "application/json"
            },
            timeout=TIMEOUT
        )
        resposta.raise_for_status()

        dados_resposta = resposta.json()

        try:
            novo_snapshot = dados_resposta["components"][0]["snapshot"]
            estado = json.loads(novo_snapshot)["data"]
            dados_mes = estado["tabDiaries"]

        except (KeyError, IndexError, TypeError, ValueError) as erro:
            raise ValueError(
                f"Não foi possível interpretar as edições de Macapá "
                f"para o mês {mes}/{mes_atual.year}."
            ) from erro

        # Extrair os registros da estrutura retornada pelo Livewire
        def percorrer_registros(objeto):

            if isinstance(objeto, dict):

                if all(
                    chave in objeto
                    for chave in ("id", "date", "title", "link")
                ):
                    yield objeto

                else:
                    for valor in objeto.values():
                        yield from percorrer_registros(valor)

            elif isinstance(objeto, list):

                for item in objeto:
                    yield from percorrer_registros(item)

        for registro in percorrer_registros(dados_mes):

            # Confirmar que o registro pertence ao mês consultado
            data_texto = registro.get("date")

            if not data_texto:
                continue

            data_publicacao = datetime.strptime(
                data_texto,
                "%d/%m/%Y"
            ).date()

            if data_publicacao.year != mes_atual.year:
                continue

            if data_publicacao.month != mes_atual.month:
                continue

            # Aplicar o intervalo solicitado
            if not data_inicio <= data_publicacao <= data_fim:
                continue

            numero = registro.get("id")
            nome = registro.get("title")
            link = registro.get("link")

            if not numero or not link:
                raise ValueError(
                    f"Edição de Macapá com campos ausentes: {registro}"
                )

            # Normalizar URL em formato Markdown
            if "](" in link and link.startswith("["):
                link = link.split("](", 1)[1].rsplit(")", 1)[0]

            url_pdf = urljoin(URL_MACAPA, link)

            nome_arquivo = Path(
                urlparse(url_pdf).path
            ).name

            if not nome_arquivo:
                nome_arquivo = str(nome or numero)

            edicoes.append({
                "municipio": "Macapá",
                "numero_edicao": str(numero),
                "data_publicacao": data_publicacao,
                "url_original": url_pdf,
                "nome_arquivo": unquote(nome_arquivo)
            })

        # Avançar para o próximo mês
        if mes_atual.month == 12:
            mes_atual = date(mes_atual.year + 1, 1, 1)
        else:
            mes_atual = date(
                mes_atual.year,
                mes_atual.month + 1,
                1
            )

    # Remover duplicidades
    edicoes_unicas = {}

    for edicao in edicoes:

        chave = (
            edicao["municipio"],
            edicao["numero_edicao"],
            edicao["data_publicacao"]
        )

        edicoes_unicas[chave] = edicao

    resultado = list(edicoes_unicas.values())

    resultado.sort(
        key=lambda item: item["data_publicacao"],
        reverse=True
    )

    if not resultado:
        raise ValueError(
            "Nenhuma edição de Macapá encontrada no intervalo."
        )

    return resultado


# 8. FILTRO DE EDIÇÕES POR DATA

def filtrar_edicoes(edicoes, data_inicio, data_fim):
    """
    Mantém somente as edições dentro do intervalo informado.
    As datas inicial e final são inclusivas.
    """

    edicoes_filtradas = [
        edicao
        for edicao in edicoes
        if data_inicio <= edicao["data_publicacao"] <= data_fim
    ]

    return edicoes_filtradas

# 8. DOWNLOAD E VALIDAÇÃO DOS PDFs

def calcular_sha256(caminho):
    """Calcula o hash SHA-256 de um arquivo."""

    sha256 = hashlib.sha256()

    with open(caminho, "rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            sha256.update(bloco)

    return sha256.hexdigest()


def baixar_pdf(edicao, diretorio):
    diretorio.mkdir(parents=True, exist_ok=True)

    caminho_pdf = diretorio / edicao["nome_arquivo"]

    # Reaproveitar arquivo existente, se for um PDF válido
    if caminho_pdf.exists():
        if caminho_pdf.read_bytes()[:5] == b"%PDF-":
            try:
                leitor = PdfReader(str(caminho_pdf))
                quantidade_paginas = len(leitor.pages)

                if quantidade_paginas > 0:
                    edicao["caminho_pdf"] = caminho_pdf
                    edicao["quantidade_paginas"] = quantidade_paginas
                    edicao["sha256"] = calcular_sha256(caminho_pdf)
                    return edicao

            except Exception:
                pass

        # Remover arquivo inválido para baixar novamente
        caminho_pdf.unlink(missing_ok=True)

    # Baixar o documento
    resposta = fazer_requisicao(edicao["url_original"])

    if not resposta.content.startswith(b"%PDF-"):
        raise ValueError(
            f"O conteúdo baixado não é um PDF: {edicao['url_original']}"
        )

    caminho_pdf.write_bytes(resposta.content)

    try:
        leitor = PdfReader(str(caminho_pdf))
        quantidade_paginas = len(leitor.pages)

        if quantidade_paginas == 0:
            raise ValueError("PDF sem páginas.")

    except Exception:
        caminho_pdf.unlink(missing_ok=True)
        raise

    edicao["caminho_pdf"] = caminho_pdf
    edicao["quantidade_paginas"] = quantidade_paginas
    edicao["sha256"] = calcular_sha256(caminho_pdf)

    return edicao


# 9. EXTRAÇÃO DE TEXTO - MACAPÁ E FORTALEZA


def extrair_texto_macapa(caminho_original):
    """
    Aplica OCR ao PDF de Macapá e extrai o texto
    do documento resultante.
    """
    caminho_original = Path(caminho_original)

    diretorio_ocr = DATA_DIR / "ocr" / "macapa"
    diretorio_ocr.mkdir(parents=True, exist_ok=True)

    caminho_ocr = diretorio_ocr / caminho_original.name

    # Verificar se já existe um OCR válido para esse PDF
    if caminho_ocr.exists():
        try:
            leitor_existente = PdfReader(str(caminho_ocr))
            leitor_original = PdfReader(str(caminho_original))

            textos_existentes = [
                pagina.extract_text() or ""
                for pagina in leitor_existente.pages
            ]

            paginas_validas = (
                len(leitor_existente.pages) == len(leitor_original.pages)
                and sum(len(texto.strip()) for texto in textos_existentes) > 0
            )

            if paginas_validas:
                print(
                    f"OCR já existente e válido: {caminho_original.name}",
                    flush=True
                )

                return {
                    "texto": "\n".join(textos_existentes),
                    "quantidade_paginas": len(leitor_existente.pages),
                    "metodo_extracao": "ocrmypdf"
                }

        except Exception:
            pass

        # Se o arquivo existente estiver inválido, removê-lo
        print(
            f"OCR anterior inválido. Refazendo: {caminho_original.name}",
            flush=True
        )
        caminho_ocr.unlink(missing_ok=True)

    # Executar OCR apenas nas páginas que ainda precisam
    comando = [
        "ocrmypdf",
        "--language", "por",
        "--deskew",
        "--skip-text",
        "--output-type", "pdf",
        str(caminho_original),
        str(caminho_ocr)
    ]

    print(f"Iniciando OCR: {caminho_original.name}", flush=True)

    resultado = subprocess.run(
        comando,
        capture_output=True,
        text=True
    )

    if resultado.returncode != 0:
        raise RuntimeError(
            f"Falha no OCR de {caminho_original.name}: "
            f"{resultado.stderr}"
        )

    if not caminho_ocr.exists():
        raise RuntimeError(
            f"O arquivo OCR não foi gerado: {caminho_original.name}"
        )

    leitor = PdfReader(str(caminho_ocr))

    textos = [
        pagina.extract_text() or ""
        for pagina in leitor.pages
    ]

    texto_completo = "\n".join(textos)

    if not texto_completo.strip():
        raise RuntimeError(
            f"O OCR não extraiu texto: {caminho_original.name}"
        )

    print(
        f"OCR concluído: {caminho_original.name} "
        f"({len(leitor.pages)} páginas, "
        f"{len(texto_completo)} caracteres)",
        flush=True
    )

    return {
        "texto": texto_completo,
        "quantidade_paginas": len(leitor.pages),
        "metodo_extracao": "ocrmypdf"
    }

def extrair_texto_fortaleza(caminho_pdf):
    """
    Extrai o texto de PDFs de Fortaleza usando pypdf.
    Os documentos investigados possuem texto digital,
    portanto não precisam de OCR.
    """

    leitor = PdfReader(str(caminho_pdf))

    textos_paginas = []

    for pagina in leitor.pages:
        texto = pagina.extract_text() or ""
        textos_paginas.append(texto)

    texto_completo = "\n\n".join(textos_paginas).strip()

    quantidade_paginas = len(leitor.pages)

    if not texto_completo:
        raise ValueError(
            f"Nenhum texto foi extraído de {caminho_pdf}"
        )

    return {
        "texto": texto_completo,
        "quantidade_paginas": quantidade_paginas,
        "metodo_extracao": "pypdf"
    }


# 10. CLASSIFICAÇÃO DO TIPO DE EDIÇÃO

def identificar_tipo_edicao(nome_arquivo):
    """
    Identifica o tipo da edição pelo nome do arquivo.

    A classificação deverá ser ajustada conforme
    a nomenclatura oficial encontrada nas fontes.
    """

    nome = nome_arquivo.lower()

    if "suplemento" in nome:
        return "suplemento"

    if "extra" in nome:
        return "extra"

    return "normal"

# 11. PADRONIZAÇÃO DOS REGISTROS

def padronizar_registro(edicao, extracao, coletado_em=None):
    if coletado_em is None:
        coletado_em = obter_data_coleta()

    return {
        "municipio": edicao["municipio"],
        "data_publicacao": edicao["data_publicacao"],
        "numero_edicao": edicao["numero_edicao"],
        "tipo_edicao": identificar_tipo_edicao(
            edicao["nome_arquivo"]
        ),
        "url_original": edicao["url_original"],
        "texto": extracao["texto"],
        "coletado_em": coletado_em,
        "sha256": edicao["sha256"],
        "quantidade_paginas": extracao["quantidade_paginas"],
        "metodo_extracao": extracao["metodo_extracao"]
    }

# 12. ARMAZENAMENTO EM PARQUET

def salvar_parquet(registros):
    """
    Salva os registros coletados em formato Parquet.
    """

    if not registros:
        raise ValueError(
            "Não existem registros para salvar."
        )

    PARQUET_DIR.mkdir(parents=True, exist_ok=True)

    df = pd.DataFrame(registros)

    df.to_parquet(
        ARQUIVO_PARQUET,
        index=False,
        engine="pyarrow"
    )

    print(f"Arquivo salvo: {ARQUIVO_PARQUET}")
    print(f"Registros salvos: {len(df)}")

    return df

# 13. CRIAR FLUXO COMPLETO

def executar_coleta(data_inicio=None, data_fim=None):
    data_inicio, data_fim = definir_intervalo(data_inicio, data_fim)

    coletado_em = obter_data_coleta()

    print("=" * 60, flush=True)
    print("INICIANDO COLETA DOS DIÁRIOS OFICIAIS", flush=True)
    print(f"Período: {data_inicio} até {data_fim}", flush=True)
    print("=" * 60, flush=True)

    # Listar edições dos dois municípios
    print("\nBuscando edições de Macapá...", flush=True)
    edicoes_macapa = listar_edicoes_macapa(data_inicio, data_fim)

    print(f"Edições encontradas em Macapá: {len(edicoes_macapa)}", flush=True)

    print("\nBuscando edições de Fortaleza...", flush=True)
    edicoes_fortaleza = listar_edicoes_fortaleza(data_inicio, data_fim)

    print(
        f"Edições encontradas em Fortaleza: {len(edicoes_fortaleza)}",
        flush=True
    )

    edicoes = edicoes_macapa + edicoes_fortaleza
    total = len(edicoes)

    print(f"\nTotal de edições encontradas: {total}", flush=True)

    registros = []
    hashes_processados = set()

    for indice, edicao in enumerate(edicoes, start=1):
        municipio = edicao["municipio"]

        diretorio = (
            MACAPA_DIR
            if municipio == "Macapá"
            else FORTALEZA_DIR
        )

        print("\n" + "=" * 60, flush=True)
        print(
            f"[{indice}/{total}] {municipio} "
            f"- Edição {edicao['numero_edicao']} "
            f"- {edicao['data_publicacao']}",
            flush=True
        )

        # Download ou reutilização do PDF existente
        print("Verificando PDF...", flush=True)

        edicao_baixada = baixar_pdf(edicao, diretorio)

        print(
            f"PDF disponível: {edicao_baixada['caminho_pdf']}",
            flush=True
        )

        # Evitar processar documentos binariamente duplicados
        chave_hash = (
            municipio,
            edicao_baixada["sha256"]
        )

        if chave_hash in hashes_processados:
            print("PDF duplicado. Ignorando esta edição.", flush=True)
            continue

        hashes_processados.add(chave_hash)

        # Extração do texto
        print("Iniciando extração de texto...", flush=True)

        if municipio == "Macapá":
            extracao = extrair_texto_macapa(
                edicao_baixada["caminho_pdf"]
            )
        else:
            extracao = extrair_texto_fortaleza(
                edicao_baixada["caminho_pdf"]
            )

        # Padronizar registro
        registro = padronizar_registro(
            edicao_baixada,
            extracao,
            coletado_em
        )

        registros.append(registro)

        print(
            f"Concluído: {len(registro['texto'])} caracteres extraídos.",
            flush=True
        )

        print(
            f"Progresso: {indice}/{total} edições verificadas.",
            flush=True
        )

    # Salvar resultado
    print("\n" + "=" * 60, flush=True)
    print("FINALIZANDO COLETA", flush=True)

    salvar_parquet(registros)

    print(f"Registros salvos: {len(registros)}", flush=True)
    print("Coleta finalizada!", flush=True)
    print("=" * 60, flush=True)

    return registros

def main():
    parser = argparse.ArgumentParser(description="Coletor de Diários Oficiais.")
    parser.add_argument("--inicio", help="YYYY-MM-DD")
    parser.add_argument("--fim", help="YYYY-MM-DD")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    executar_coleta(args.inicio, args.fim)

if __name__ == "__main__":
    main()
