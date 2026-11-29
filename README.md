# Coleta de diários oficiais: Macapá e Fortaleza

Projeto de coleta, extração e validação de edições dos Diários Oficiais de Macapá (AP) e Fortaleza (CE), considerando o período de 60 dias.

## Fontes e estratégia de coleta

**Macapá (AP):** o portal utiliza WordPress e Livewire para disponibilizar as listagens. Durante a investigação, identificou-se que a paginação observada não apresentava a navegação esperada entre as edições. A recuperação dos dados foi reconstruída a partir das requisições do componente Livewire, incluindo interações mensais. Os documentos são PDFs digitalizados, exigindo OCR para extração textual.

**Fortaleza (CE):** o portal utiliza uma aplicação React que consulta dados por meio de uma API. A investigação dos arquivos JavaScript permitiu identificar endpoints utilizados na consulta e recuperação das edições e dos documentos. Os PDFs analisados permitem extração textual direta.

## Execução

O coletor está implementado em `collector.py`, com funções para consultar as fontes, filtrar edições por período, baixar documentos, extrair texto, calcular hashes e armazenar os dados.

```bash
python3 collector.py --inicio AAAA-MM-DD --fim AAAA-MM-DD
```

A verificação é realizada separadamente:

```bash
python3 verify.py --inicio AAAA-MM-DD --fim AAAA-MM-DD
```

## Dados e armazenamento

Os dados são armazenados em `data/parquet/diarios_oficiais.parquet`, em formato Parquet. O formato foi escolhido por sua eficiência no armazenamento, compactação e processamento de dados estruturados.

Cada registro representa uma edição e contém município, data de publicação, número e tipo de edição, URL original, texto extraído, timestamp da coleta com fuso horário, hash SHA-256, quantidade de páginas e método de extração.

## Cobertura e validação

A coleta realizada entre 29/09/2026 e 27/11/2026 reuniu 78 edições, sendo 39 de cada município.

A cobertura foi verificada comparando as edições recuperadas das listagens das fontes com os registros armazenados, utilizando município, número da edição e data de publicação como chave de comparação. Foram identificadas 78 edições nas fontes consultadas e 78 registros únicos no Parquet, sem registros ausentes ou excedentes nessa comparação.

O `verify.py` verifica campos obrigatórios, datas, intervalo, municípios, conteúdo textual, quantidade de páginas, duplicidades, hashes, URLs e timestamps.

## Limitações e melhorias

A coleta depende da estrutura dos portais. Em Macapá, alterações no componente Livewire ou na organização das listagens podem interromper a recuperação. Em Fortaleza, mudanças nos endpoints ou parâmetros da API podem afetar o coletor.

Verifiquei a cobertura das edições comparando as edições retornadas pelas listagens de ambos os portais com os registros armazenados no Parquet, utilizando município, número da edição e data de publicação como chave de comparação.

A extração OCR de documentos digitalizados é a etapa mais frágil, pois depende da qualidade das imagens e pode produzir erros de reconhecimento, organização ou omissão de conteúdo. A verificação automatizada utiliza indicadores de qualidade, mas não garante fidelidade integral ao documento original.

Em ambos os casos (Fortaleza e Macapá), alterações no formato dos PDFs poderiam afetar a extração textual e, consequentemente, a qualidade dos registros. 

Com mais tempo, implementaria:
1. Identificação de obstáculos comuns (como PDF digitalizado na horizontal).
2. Testes automatizados.
3. Validação textual por página.
4. Monitoramento das fontes.
5. Tratamento adicional de falhas e inconsistências.
6. Implementação de retomada real com checkpoints e Parquet incremental.
7. Acrescentar tempo durante o processo de cada pdf.
8. Evoluiria a organização do código, separando os coletores pra fonte e os processos de extração e validação em módulos independentes.
9. Ampliaria as verificações de qualidade para contemplar dimnsões como acurácia, consistência e integridade documental.
10. Função de completude no script verify.py.
11. Classificação do tipo para 'normal, extra ou suplemento'.



## Uso de IA

A IA foi utilizada como apoio à investigação das fontes, análise de requisições, elaboração e revisão de funções, depuração,criação de código e documentação. As sugestões foram testadas, adaptadas e, quando necessário, descartadas, priorizando soluções compatíveis com o comportamento real dos portais e com o ambiente de execução. O código e os resultados foram revisados durante o desenvolvimento.
