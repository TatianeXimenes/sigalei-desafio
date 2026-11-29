import argparse
import sys
from pathlib import Path

import pandas as pd

# Configurações

#ARQUIVO_PADRAO = Path("/home/tatiane/repositorios/sigalei-desafio/data/parquet/diarios_oficiais.parquet")
ARQUIVO_PADRAO = Path(__file__).resolve().parent / "data/parquet/diarios_oficiais.parquet"

COLUNAS_OBRIGATORIAS = [
    "municipio",
    "data_publicacao",
    "numero_edicao",
    "tipo_edicao",
    "url_original",
    "texto",
    "coletado_em",
    "sha256",
    "quantidade_paginas",
    "metodo_extracao",
]

CAMPOS_CRITICOS = [
    "municipio",
    "data_publicacao",
    "numero_edicao",
    "url_original",
    "texto",
    "coletado_em",
    "sha256",
    "quantidade_paginas",
    "metodo_extracao",
]

MUNICIPIOS_ESPERADOS = ["Macapá", "Fortaleza"]


# Argumentos de execução

def interpretar_argumentos():

    parser = argparse.ArgumentParser(
        description="Verificação de qualidade da coleta de Diários Oficiais."
    )

    parser.add_argument(
        "--arquivo",
        default=str(ARQUIVO_PADRAO),
        help="Caminho para o arquivo Parquet."
    )

    parser.add_argument(
        "--inicio",
        help="Data inicial da coleta (YYYY-MM-DD)."
    )

    parser.add_argument(
        "--fim",
        help="Data final da coleta (YYYY-MM-DD)."
    )

    parser.add_argument(
        "--min-texto",
        type=int,
        default=1000,
        help="Quantidade mínima de caracteres por documento."
    )

    return parser.parse_args()



# Relatório

class Relatorio:

    def __init__(self):

        self.erros = []
        self.avisos = []

    def erro(self, mensagem):

        self.erros.append(mensagem)
        print(f"[ERRO] {mensagem}")

    def aviso(self, mensagem):

        self.avisos.append(mensagem)
        print(f"[AVISO] {mensagem}")

    def ok(self, mensagem):

        print(f"[OK] {mensagem}")

    def resumo(self):

        print("\n" + "=" * 60)
        print("RESUMO DA VERIFICAÇÃO")
        print("=" * 60)

        print("Total de erros:", len(self.erros))
        print("Total de avisos:", len(self.avisos))

        if self.erros:

            print("\nVERIFICAÇÃO REPROVADA.")
            print("Foram encontrados problemas que precisam ser corrigidos.")

        elif self.avisos:

            print("\nVERIFICAÇÃO CONCLUÍDA COM AVISOS.")
            print("Revise os pontos identificados.")

        else:

            print("\nVERIFICAÇÃO APROVADA.")
            print("Nenhum problema foi identificado pelos critérios aplicados.")



# Carregamento

def carregar_parquet(caminho, relatorio):

    caminho = Path(caminho)

    if not caminho.exists():

        relatorio.erro(
            f"Arquivo Parquet não encontrado: {caminho}"
        )

        return None

    try:

        df = pd.read_parquet(caminho)

        relatorio.ok(
            f"Arquivo carregado: {caminho}"
        )

        relatorio.ok(
            f"Quantidade de registros: {len(df)}"
        )

        return df

    except Exception as exc:

        relatorio.erro(
            f"Falha ao ler o Parquet: {exc}"
        )

        return None



# Estrutura

def verificar_estrutura(df, relatorio):

    colunas_ausentes = [
        coluna
        for coluna in COLUNAS_OBRIGATORIAS
        if coluna not in df.columns
    ]

    if colunas_ausentes:

        relatorio.erro(
            f"Colunas ausentes: {colunas_ausentes}"
        )

        return False

    relatorio.ok(
        "Todas as colunas obrigatórias estão presentes."
    )

    return True



# Campos críticos

def verificar_campos_criticos(df, relatorio):

    for coluna in CAMPOS_CRITICOS:

        valores_vazios = (
            df[coluna].isna()
            | df[coluna].astype(str).str.strip().eq("")
        )

        quantidade = int(valores_vazios.sum())

        if quantidade > 0:

            relatorio.erro(
                f"{coluna}: {quantidade} valores vazios."
            )

        else:

            relatorio.ok(
                f"{coluna}: nenhum valor vazio."
            )



# Datas

def verificar_datas(df, relatorio, inicio=None, fim=None):

    datas = pd.to_datetime(
        df["data_publicacao"],
        errors="coerce"
    )

    datas_invalidas = datas.isna()

    quantidade_invalidas = int(datas_invalidas.sum())

    if quantidade_invalidas > 0:

        relatorio.erro(
            f"Datas inválidas: {quantidade_invalidas}."
        )

    else:

        relatorio.ok(
            "Todas as datas de publicação são válidas."
        )

    if inicio is not None:

        data_inicio = pd.to_datetime(inicio)

        fora_inicio = datas < data_inicio

        quantidade = int(fora_inicio.sum())

        if quantidade > 0:

            relatorio.erro(
                f"{quantidade} registros anteriores ao período solicitado."
            )

    if fim is not None:

        data_fim = pd.to_datetime(fim)

        fora_fim = datas > data_fim

        quantidade = int(fora_fim.sum())

        if quantidade > 0:

            relatorio.erro(
                f"{quantidade} registros posteriores ao período solicitado."
            )

    if inicio is not None and fim is not None:

        relatorio.ok(
            f"Período esperado: {inicio} a {fim}."
        )



# Municípios

def verificar_municipios(df, relatorio):

    municipios_encontrados = set(
        df["municipio"].dropna().astype(str).str.strip()
    )

    for municipio in MUNICIPIOS_ESPERADOS:

        if municipio not in municipios_encontrados:

            relatorio.erro(
                f"Município ausente: {municipio}."
            )

        else:

            relatorio.ok(
                f"Município presente: {municipio}."
            )

    municipios_inesperados = (
        municipios_encontrados
        - set(MUNICIPIOS_ESPERADOS)
    )

    if municipios_inesperados:

        relatorio.aviso(
            f"Municípios não previstos: {municipios_inesperados}."
        )

    print("\nQuantidade por município:")

    print(
        df["municipio"].value_counts(dropna=False)
    )



# Texto extraído

def verificar_textos(df, relatorio, minimo):

    textos = df["texto"].fillna("").astype(str)

    tamanhos = textos.str.len()

    textos_vazios = tamanhos.eq(0)

    quantidade_vazios = int(textos_vazios.sum())

    if quantidade_vazios > 0:

        relatorio.erro(
            f"Textos vazios: {quantidade_vazios}."
        )

    else:

        relatorio.ok(
            "Nenhum texto vazio."
        )

    textos_insuficientes = tamanhos < minimo

    quantidade_insuficientes = int(
        textos_insuficientes.sum()
    )

    if quantidade_insuficientes > 0:

        relatorio.erro(
            f"{quantidade_insuficientes} textos com menos de "
            f"{minimo} caracteres."
        )

        print("\nRegistros com textos insuficientes:")

        display_df = df.loc[
            textos_insuficientes,
            ["municipio", "data_publicacao", "numero_edicao"]
        ]

        print(display_df.to_string(index=False))

    else:

        relatorio.ok(
            f"Todos os textos possuem pelo menos {minimo} caracteres."
        )

    # Indicador simples de proporção de caracteres alfabéticos
    proporcoes = textos.apply(
        lambda texto: (
            sum(caractere.isalpha() for caractere in texto)
            / len(texto)
            if len(texto) > 0
            else 0
        )
    )

    textos_suspeitos = proporcoes < 0.20

    quantidade_suspeitos = int(
        textos_suspeitos.sum()
    )

    if quantidade_suspeitos > 0:

        relatorio.aviso(
            f"{quantidade_suspeitos} textos com proporção "
            "de caracteres alfabéticos inferior a 20%."
        )

        print("\nTextos suspeitos:")

        print(
            df.loc[
                textos_suspeitos,
                ["municipio", "data_publicacao", "numero_edicao"]
            ].to_string(index=False)
        )

    else:

        relatorio.ok(
            "Nenhum texto apresentou proporção "
            "de caracteres alfabéticos inferior a 20%."
        )

    print("\nEstatísticas do tamanho dos textos:")

    print(tamanhos.describe())

    print("\nTamanho dos textos por município:")

    print(
        df.assign(tamanho_texto=tamanhos)
        .groupby("municipio")["tamanho_texto"]
        .describe()
    )



# Páginas

def verificar_paginas(df, relatorio):

    paginas = pd.to_numeric(
        df["quantidade_paginas"],
        errors="coerce"
    )

    invalidas = paginas.isna() | (paginas <= 0)

    quantidade = int(invalidas.sum())

    if quantidade > 0:

        relatorio.erro(
            f"Quantidade de páginas inválida: {quantidade} registros."
        )

    else:

        relatorio.ok(
            "Todas as edições possuem quantidade de páginas válida."
        )



# Duplicidades

def verificar_duplicidades(df, relatorio):

    chave = [
        "municipio",
        "data_publicacao",
        "numero_edicao"
    ]

    duplicados = df.duplicated(
        subset=chave,
        keep=False
    )

    quantidade = int(duplicados.sum())

    if quantidade > 0:

        relatorio.erro(
            f"Registros duplicados pela chave da edição: {quantidade}."
        )

        print("\nEdições duplicadas:")

        print(
            df.loc[
                duplicados,
                chave
            ].to_string(index=False)
        )

    else:

        relatorio.ok(
            "Nenhuma duplicidade na chave da edição."
        )

    hashes = (
        df["sha256"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    hashes_validos = hashes.str.fullmatch(
        r"[a-fA-F0-9]{64}"
    )

    quantidade_invalidos = int(
        (~hashes_validos).sum()
    )

    if quantidade_invalidos > 0:

        relatorio.erro(
            f"Hashes inválidos: {quantidade_invalidos}."
        )

    else:

        relatorio.ok(
            "Todos os hashes possuem formato SHA-256 válido."
        )

    duplicados_hash = (
        hashes.ne("")
        & hashes.duplicated(keep=False)
    )

    quantidade_hashes_repetidos = int(
        duplicados_hash.sum()
    )

    if quantidade_hashes_repetidos > 0:

        relatorio.aviso(
            f"Hashes repetidos: {quantidade_hashes_repetidos} registros."
        )

        print("\nHashes repetidos:")

        print(
            df.loc[
                duplicados_hash,
                ["municipio", "data_publicacao", "numero_edicao", "sha256"]
            ].to_string(index=False)
        )

    else:

        relatorio.ok(
            "Nenhum hash repetido."
        )



# URLs

def verificar_urls(df, relatorio):

    urls = (
        df["url_original"]
        .fillna("")
        .astype(str)
        .str.strip()
    )

    urls_invalidas = ~urls.str.startswith(
        ("http://", "https://")
    )

    quantidade = int(urls_invalidas.sum())

    if quantidade > 0:

        relatorio.erro(
            f"URLs inválidas ou ausentes: {quantidade}."
        )

        print("\nURLs inválidas:")

        print(
            df.loc[
                urls_invalidas,
                ["municipio", "data_publicacao", "numero_edicao", "url_original"]
            ].to_string(index=False)
        )

    else:

        relatorio.ok(
            "Todas as URLs possuem formato esperado."
        )



# Coleta

def verificar_coleta(df, relatorio):

    datas = pd.to_datetime(
        df["coletado_em"],
        errors="coerce"
    )

    invalidas = datas.isna()

    quantidade = int(invalidas.sum())

    if quantidade > 0:

        relatorio.erro(
            f"Datas de coleta inválidas: {quantidade}."
        )

    else:

        relatorio.ok(
            "Todas as datas de coleta são válidas."
        )

    # Verificar se os timestamps possuem fuso horário
    timestamps_sem_fuso = []

    for valor in datas.dropna():

        if valor.tzinfo is None:

            timestamps_sem_fuso.append(valor)

    if timestamps_sem_fuso:

        relatorio.aviso(
            f"{len(timestamps_sem_fuso)} timestamps "
            "sem informação de fuso horário."
        )

    else:

        relatorio.ok(
            "Timestamps possuem informação de fuso horário."
        )



# Execução principal

def executar_verificacao(args):

    relatorio = Relatorio()

    print("=" * 60)
    print("VERIFICAÇÃO DA COLETA DE DIÁRIOS OFICIAIS")
    print("=" * 60)

    df = carregar_parquet(
        args.arquivo,
        relatorio
    )

    if df is None:

        relatorio.resumo()

        return 1

    if df.empty:

        relatorio.erro(
            "O Parquet está vazio."
        )

        relatorio.resumo()

        return 1

    if not verificar_estrutura(df, relatorio):

        relatorio.resumo()

        return 1

    print("\n--- CAMPOS CRÍTICOS ---")

    verificar_campos_criticos(
        df,
        relatorio
    )

    print("\n--- DATAS ---")

    verificar_datas(
        df,
        relatorio,
        args.inicio,
        args.fim
    )

    print("\n--- MUNICÍPIOS ---")

    verificar_municipios(
        df,
        relatorio
    )

    print("\n--- TEXTO ---")

    verificar_textos(
        df,
        relatorio,
        args.min_texto
    )

    print("\n--- PÁGINAS ---")

    verificar_paginas(
        df,
        relatorio
    )

    print("\n--- DUPLICIDADES E HASHES ---")

    verificar_duplicidades(
        df,
        relatorio
    )

    print("\n--- URLs ---")

    verificar_urls(
        df,
        relatorio
    )

    print("\n--- DATA DE COLETA ---")

    verificar_coleta(
        df,
        relatorio
    )

    relatorio.resumo()

    if relatorio.erros:

        return 1

    return 0



# Programa

if __name__ == "__main__":

    args = interpretar_argumentos()

    codigo_saida = executar_verificacao(args)

    sys.exit(codigo_saida)
