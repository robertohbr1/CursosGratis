# Buscador de Cursos Grátis (Udemy & Multi-Plataformas)

Ferramenta de linha de comando em Python 3.12 (sem dependências externas de runtime) para buscar cursos grátis e cupons com 100% de desconto na Udemy e em outras plataformas educacionais, com saída no terminal, Markdown, JSON ou relatório HTML interativo no navegador padrão.

## Plataformas e fontes consultadas

- `real_discount` (`cdn.real.discount/api/courses`) — API JSON com cupons 100% OFF e cursos $0 da Udemy
- `class_central` (`classcentral.com`) — Catálogo multi-plataforma de cursos permanentemente grátis (**Udemy**, **Coursera**, **edX**, **freeCodeCamp**, **Udacity**, **FutureLearn**, **MIT OpenCourseWare**, **Kaggle**, **Scrimba**, **SAP Learning** e universidades)
- `microsoft_learn` (`learn.microsoft.com/api/catalog/`) — API oficial do catálogo da **Microsoft Learn** (cursos e trilhas gratuitas em PT-BR, EN e ES)
- `fundacao_bradesco` (`ev.org.br/cursos`) — Catálogo gratuito em português da **Fundação Bradesco (Escola Virtual)**
- `studybullet` (`studybullet.com/feed/`) — Feed RSS (cupons Udemy)
- `tutorialbar` (`tutorialbar.com/feed/`) — Feed RSS (cupons Udemy)
- `discudemy` (`discudemy.com/feed`) — Feed RSS (cupons Udemy)
- `freebiesglobal` (`freebiesglobal.com/feed/`) — Feed RSS (cupons Udemy)

## Como usar

Você pode executar diretamente com `python buscar.py` (ou `python -m udemy_finder`, ou `udemy-finder` se instalar via `pip install -e .`).

### Modo interativo

```bash
python buscar.py
```

O programa pergunta os assuntos separados por vírgula (ou Enter para listar os mais recentes).

### Passando assuntos e abrindo HTML no navegador padrão

```bash
python buscar.py --no-interactive -n 60 -o cursos_gratis.html --open
python buscar.py python docker "machine learning" --open
python buscar.py "ia, excel, power bi" -p "udemy, microsoft, bradesco, coursera" --open
python buscar.py -t "react,typescript" --lang pt,en -n 20 -f html -o react.html
```

### Opções principais

- `-t`, `--topics`: assuntos separados por vírgula (pode combinar com argumentos posicionais)
- `-p`, `--platforms`: filtrar por plataforma(s) separadas por vírgula (ex: `udemy, coursera, microsoft, bradesco`; padrão: todas)
- `-l`, `--lang`: idiomas desejados (`pt`, `en`, `es`, `all` — padrão: `pt,en`)
- `--type`: filtrar por tipo de oferta (`all`, `coupon`, `free` — padrão: `all`)
- `-s`, `--sources`: fontes específicas separadas por vírgula
- `-n`, `--limit`: máximo de cursos exibidos (padrão: `25`)
- `--pages`: páginas da API Real Discount por consulta (padrão: `2`)
- `--no-resolve-links`: não abrir páginas dos feeds RSS para extrair o link direto da Udemy
- `--allow-aggregator-links`: permite exibir links de agregadores caso o link direto da Udemy não seja resolvido
- `-f`, `--format`: formato de saída (`terminal`, `markdown`, `json`, `html` — padrão: `terminal`)
- `-o`, `--output`: salvar resultado em arquivo (infere `.html`, `.json` ou `.md` automaticamente se `--format` não for informado)
- `--open`: gera relatório HTML (`cursos_gratis.html` por padrão se `-o` não for informado) e abre no navegador padrão
- `--no-interactive`: não pedir assuntos via prompt quando nenhum assunto for passado

### Exemplos úteis

```bash
# Relatório HTML multi-plataforma aberto no navegador padrão
python buscar.py --no-interactive -n 60 -o cursos_gratis.html --open

# Apenas cursos gratuitos em português (Microsoft Learn, Bradesco, Coursera, Udemy)
python buscar.py python dados --lang pt --type free --open

# Apenas cupons 100% OFF da Udemy sobre IA
python buscar.py ia --platforms udemy --type coupon

# Exportar busca para Markdown ou JSON
python buscar.py python aws -o resultados.md
python buscar.py react -f json -o react.json --no-interactive
```

## Segurança

- **Validação estrita de URLs:** URLs da Udemy aceitam somente `https://udemy.com/course/...` ou `https://www.udemy.com/course/...`; URLs das demais plataformas são validadas para HTTPS público com allowlist por domínio e remoção de parâmetros de rastreamento (`WT.mc_id`).
- **Relatório HTML seguro:** todo texto externo no HTML é escapado contra XSS (`html.escape`), links validam esquema `https://` com `rel="noopener noreferrer"`, e os filtros em JavaScript usam apenas atributos `dataset` sem `innerHTML`.
- **Proteção contra spoofing no terminal:** sequências de escape ANSI e caracteres de controle são removidos de títulos, cupons e mensagens vindos de fontes externas.
- **Cliente HTTP endurecido:** bloqueia esquemas não-HTTPS, hosts locais/IPs privados (inclusive em redirecionamentos), limita redirecionamentos a 5 saltos e impõe teto de 2 MB por resposta.
- **Parsing XML seguro:** feeds contendo declarações `<!DOCTYPE` ou `<!ENTITY` são rejeitados antes do parsing.

## Testes

```bash
python -m pytest -v
```
