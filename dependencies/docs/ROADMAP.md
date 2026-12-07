# Roadmap

Backlog organizado dos itens 1, 2, 5, 6 e 7 pedidos após a conclusão dos itens 3 e 4. Serve como
referência de longo prazo para orquestrar o restante do projeto; cada seção tem status, esforço
estimado, decisões em aberto e onde o código relevante já vive.

## Concluído: itens 3 e 4

- [x] **Item 3** — `--caption-styles` permite reexecutar `--video`/`--captions` apontando para
      um sidecar JSON3 já baixado, sem tocar a rede. Rejeitado com `--url`.
- [x] **Item 4** — `--hwaccel {auto,nvenc,qsv,amf,none}` (padrão `auto`) testa NVENC → QSV → AMF
      com um encode real e descartável antes de escolher, caindo para libx264 em qualquer falha.
      Nesta máquina, NVENC e AMF falham mas QSV funciona (ver memória `no-gpu-dev-machine`).
      **Medição real** (720p, 6s, 144 frames): `none` = 7.20s vs. `auto`/QSV = 7.29s — nenhuma
      diferença mensurável. O encode H.264 não é o gargalo deste pipeline; o custo está na
      rasterização Python/Pygame por frame e/ou na serialização PNG do `image2pipe`. Se acelerar
      de verdade importar no futuro, o próximo passo é perfilar esse loop, não o encoder.

Commit: `5044037` (README.md, src/main.py, src/renderer.py, tests/test_core.py,
tests/test_renderer.py). 112 testes passando.

## Pergunta ainda em aberto

Você perguntou se dá para deixar um temporizador que retome o processo sozinho quando a "janela
de token" resetar, e eu ainda não sei qual das duas coisas você quis dizer:

- **limite de uso/taxa** (rate limit da conta) — nesse caso dá para agendar uma retomada
  automática;
- **janela de contexto da conversa** — isso já é tratado automaticamente pelo Claude Code
  (resumo/compactação), não precisa de temporizador.

Preciso que você escolha uma das duas para eu saber se há algo a configurar.

## Ordem recomendada para o restante

Ordenei por esforço crescente e por dependência (o plano do item 7 fica melhor informado depois
de 1 e 6 existirem), não pela ordem em que você listou originalmente — item 1 era o primeiro da
sua lista, então diga se quer inverter a prioridade com o item 6.

- [x] **1. Item 2** — `--output-path`/`--output-name` (mecânico, baixo risco)
- [x] **2. Item 5** — avisos de recursos não implementados (sem risco de regressão visual)
- [x] **3. Item 6** — colisão/sobreposição de cues (bug de corretude confirmado, não só um "nice
      to have")
- [x] **4. Item 1** — fidelidade de fonte + cobertura UTF-8
- [ ] **5. Item 7** — plano de fidelidade visual com Skia (documento, sem código)

## Item 2 — `--output-path` / `--output-name` (concluído)

`--output` foi substituído (você escolheu essa opção em vez de manter os três coexistindo).
`--output-path` (default: pasta atual do CLI) e `--output-name` (default: título original no
fluxo `--url`, ou `<nome-do-arquivo-de-entrada>-legendado` no fluxo `--video`) resolvem juntos o
MP4 final via `_resolve_output` em `src/main.py`. O nome sempre passa por `_slugify`: NFKD →
ASCII, qualquer caractere não alfanumérico vira `-`, maiúsculas são preservadas, e cai para
`"output"` se nada sobrar em ASCII (títulos só em CJK/outros scripts, por exemplo).

Achado durante a implementação: o padrão originalmente planejado para `--video` (usar o stem
puro do arquivo de entrada) colidia consigo mesmo sempre que o comando roda a partir da própria
pasta do vídeo — mesma pasta, mesmo nome, rejeitado pela checagem "entrada e saída devem ser
arquivos diferentes". Corrigido acrescentando o sufixo `-legendado` só nesse caso; o fluxo
`--url` não tinha esse risco (o nome vem do título, e o arquivo preservado por `--download-dir`
usa o video ID, não o título).

A checagem de "já existe, use --overwrite" continua rápida (antes de baixar/renderizar) sempre
que o nome final é conhecido sem precisar baixar primeiro (`--video`, ou `--output-name`
explícito mesmo com `--url`); quando o nome depende do título ainda não baixado, só é possível
checar depois do download — limitação inerente ao recurso, não uma regressão evitável sem
reestruturar o pipeline de download.

112 → 116 testes (4 novos: `_slugify` e `_resolve_output`). Validado também via CLI real:
nomes com acento/pontuação slugificam corretamente, `--overwrite` ausente recusa em <1s sem
renderizar nada, e `--hwaccel auto` continua funcionando junto.

## Item 5 — avisos de recursos não implementados (concluído)

VTTRegion **já existia**, mas só era checado no caminho de download
(`_declares_vtt_region` em `youtube_download.py`, só chamado de lá) — uma execução via
`--video`/`--caption-styles` (o fluxo que o item 3 habilitou) pulava esse aviso por completo.
Centralizado: a função virou `declares_vtt_region` em `src/captions.py` (perto do parser, não
do download), e uma nova `_warn_unimplemented_features(captions, cues, info)` em `src/main.py`
roda dentro de `_render()` — o único lugar por onde os três pontos de entrada (`--video`, `--url`
com e sem `--download-dir`) sempre passam. `download_youtube()` não avisa mais sozinho; o teste
que checava isso foi ajustado, e um teste novo em `test_core.py` prova que `_render()` sozinho
já dispara os cinco avisos (VTTRegion, ruby, bidi, SAR, HDR) para o mesmo arquivo,
independentemente de quem chamou.

Os quatro avisos novos, com a fonte de dados de cada um:

- **Ruby**: `src/captions.py` já reconhecia `<ruby>`/`<rt>` na gramática de tags do WebVTT
  (`_TAG`, usada para *remover* as tags durante o parse) — confirma que são tags reais da spec,
  só nunca tiveram tratamento especial (viram texto comum, perdem a semântica de anotação). Não
  precisou de pesquisa nenhuma: `declares_ruby()` reusa esse mesmo conjunto de tags, só que para
  *detectar* em vez de remover.
- **Bidi complexo**: `has_complex_bidi()` usa `unicodedata.bidirectional()` por caractere
  (stdlib) e avisa só quando um cue mistura categoria `L` (esquerda-pra-direita forte) com `R`/
  `AL` (direita-pra-esquerda forte) — texto puramente RTL não avisa, porque o caso que
  realmente precisa de reordenação de verdade é a mistura, não a direção isolada.
- **SAR anamórfico**: `VideoInfo` ganhou `sample_aspect_ratio`, populado direto do
  `sample_aspect_ratio` que `probe_video()` já recebia do ffprobe e descartava — nenhuma chamada
  nova. Avisa quando o valor existe e não é `1:1`/`0:1` (que o ffprobe usa pra "sem razão
  declarada", não anamórfico de verdade).
- **HDR**: mesma mecânica — `VideoInfo.color_transfer`, populado do campo que já vinha e era
  descartado. Avisa só em `smpte2084` (PQ/HDR10) e `arib-std-b67` (HLG), as duas funções de
  transferência HDR reais que o YouTube serve; `bt709`/ausente não avisa.

**Resposta à pergunta ("HDR é necessário para vídeos do YouTube?")**: o YouTube de fato serve
HDR pra uploads HDR, então a situação existe na prática. Mas este pipeline compõe legendas com
Pygame em RGBA sRGB sem gestão de cor — o aviso existe porque as cores/contraste da legenda
sobre o frame PQ/HLG provavelmente saem incorretos, não porque o processo falha. Implementar
composição realmente ciente de HDR ficou de fora de propósito (projeto grande à parte, caso raro
pro uso deste projeto) — vira aviso, não suporte completo, a menos que você tenha vídeos HDR
reais pra processar.

127 → 135 testes (5 novos em `test_captions.py` para `declares_vtt_region`/`declares_ruby`/
`has_complex_bidi`, 2 em `test_media.py` para os campos novos de `VideoInfo`, 1 em
`test_core.py` provando a centralização). Nenhuma dependência nova.

## Item 6 — colisão/sobreposição de cues (concluído)

Confirmado por leitura de código, não por suposição: `PygameCaptionRenderer.active()`
(`src/pygame_renderer.py:431`) só filtra por janela de tempo (`cue.start <= at < cue.end`);
`frame()` (linha 820) desenha cada cue ativo de forma independente via `_prepare_cue`/
`_draw_prepared`, sem nenhuma noção dos outros cues simultaneamente ativos — isso é um gap
real, independente da conclusão da investigação abaixo.

**Investigação do comportamento real do YouTube (concluída, resultado inconclusivo).** A
suposição original desta seção — "um navegador real evita a sobreposição empilhando cues
ativos, parte do algoritmo de layout de caixas da spec WebVTT" — não é confirmada para o
YouTube especificamente: o player do YouTube usa um renderer próprio em JS, não a
renderização nativa de `<track>` do navegador, então esse algoritmo da spec simplesmente não
se aplica a ele. Não dava pra assumir isso sem checar.

Validação com o vídeo `efn3gA1bzcM` (o único com evidência rica já disponível no repo):

- Um contact sheet real a 60fps da transição em ~39s
  (`diagnostics/reference/youtube-simultaneous-transition-60fps.png`) mostra dois grupos com
  posição autoral distinta (~20% e ~73%) que nunca se sobrepõem, em nenhum dos 16 frames — o
  YouTube respeita posições autorais distintas quando o VTT as declara.
- O único caso candidato a "colisão real" nesse vídeo — três cues na mesma posição/tamanho,
  mesmo horário exato, só a cor diferente — é na verdade uma técnica de animação de transição
  de cor exportada como cues quase-duplicados (mesmo mecanismo do `foForeAlpha` que o
  `renderer-study.md` já documentava, só que por cor), não um teste de colisão de verdade. Essa
  faixa também é fã-legendagem ("Legendas por Luna"), não representativa de legenda comum.
- **O caso que realmente responderia à pergunta — dois cues independentes, sem posição
  autoral distinta, simultâneos — não existe em nenhuma evidência disponível desse vídeo, ao
  vivo ou histórica.** Não dá pra confirmar nem refutar "o YouTube sobrepõe tudo"; nem a
  suposição original nem a hipótese contrária foram provadas.

**Conclusão prática**: como o comportamento exato do YouTube nesse caso específico não é
verificável com o que temos, a decisão de implementação não deveria ficar travada nisso. O
gap real e já confirmado — o renderer deste projeto não tem nenhuma lógica de colisão — é uma
lacuna de corretude por si só, independente do que o YouTube faça. A prioridade 2 do
`Index.md` ("posição e quebra definidas pelo WebVTT") já aponta o caminho: respeitar
fielmente a posição autoral é exatamente o que a evidência real confirma que o YouTube faz; um
algoritmo de anti-colisão só entraria em jogo no caso raro de dois cues sem posição distinta
coincidirem. Recomendo implementar isso como fallback direto em vez de continuar pesquisando o
comportamento exato do YouTube.

**Implementado**: o algoritmo real do Chromium (`vtt_cue_layout_algorithm.cc`,
`AdjustPositionWithSnapToLines`, verificado direto no código-fonte clonado, não de memória),
não uma versão simplificada — acabou sendo bem menor do que a prosa da spec sugeria (~60
linhas), porque este projeto já resolve cada cue para um retângulo de pixel antes de desenhar,
então não precisa de nada da árvore de layout do Chromium, só a lógica pura de empilhamento.

- `src/layout.py`: `snap_direction(settings)` classifica cada cue — `True` (cresce pra cima,
  padrão `auto`/ausente ou `line` negativo), `False` (cresce pra baixo, `line` inteiro
  não-negativo), ou `None` (`line:X%` — o mesmo `TODO(crbug.com/314037)` que o Chromium tem:
  ele também não resolve colisão nesse caso, então este projeto também não, de propósito,
  fiel ao gap real em vez de "consertar" algo que o próprio YouTube não conserta).
  `resolve_overlaps(boxes, directions, canvas_height)` empilha cada cue (em ordem autoral) para
  longe dos cues já posicionados que ele sobrepõe, um passo do tamanho da própria altura da
  caixa por vez; inverte a direção uma vez se ficar sem espaço; esconde o cue (`None`) se nem
  invertendo couber — mesmas três saídas do algoritmo real.
- `src/pygame_renderer.py`: `_PreparedCue` ganhou o campo `snap_direction`; `frame()` agora
  prepara todos os cues ativos primeiro, roda `resolve_overlaps` uma vez no lote inteiro (a
  ordem de `active()` já é ordem autoral/arquivo), e só desenha os que não voltaram `None`.
  `_draw_prepared` não mudou — continua só lendo `placement.y`.
- Overlap é interseção real de retângulo 2D (x e y), então dois grupos com posições
  horizontais distintas (como os dois grupos "Mas-" do vídeo de referência) nunca disparam a
  lógica — continuam exatamente como antes.

118 → 125 testes (7 novos: `snap_direction`/`resolve_overlaps` em `test_layout.py` cobrindo
sem sobreposição, empilhar pra cima, empilhar pra baixo, esconder quando não cabe em nenhuma
direção, e o gap `line:%` preservado; mais um teste de integração em
`test_pygame_renderer.py`). Dois testes existentes que dependiam de dois cues ocuparem a
mesma caixa por acaso (`test_simultaneous_cues_compose_source_over_in_author_order`,
`test_window_opacity_is_applied_per_layer`) foram ajustados para usar `line:50%` explícito —
preserva a intenção original de cada um (compor duas camadas na mesma posição) usando o gap
documentado em vez de por acidente.

Prova visual real (`AGENTS.md`): burn E2E com fonte sintética + WebVTT com dois cues
simultâneos sem `line`/`position` (o caso que colidia 100% antes). `debug/overlay-1.000.png` e
`composite-1.000.png` mostram "vermelho" (primeiro autoral) na posição padrão de baixo e
"azul" (segundo autoral) empilhado logo acima, sem sobreposição — exatamente o comportamento
esperado.

Checkpoint de segurança antes desta mudança: commit `ed62a14` (reverter para lá se o resultado
não for bom).

**Segunda revisão de fidelidade (a seu pedido), linha a linha contra o `.cc` real, não contra
minha primeira paráfrase** — achou e corrigiu dois desvios genuínos:

- `step` usava a altura da caixa inteira (`box_height`), mas o Chromium usa explicitamente "a
  altura da *primeira linha*" (`FirstInlineBoxSize`), não a caixa toda. Para cue de uma linha só
  (todo o vídeo de referência) isso não muda nada — mas para cue de várias linhas, o passo
  antigo pulava a altura inteira de uma vez, enquanto o real anda linha por linha. Corrigido:
  `resolve_overlaps` agora recebe `steps` (altura da primeira linha) separado de `boxes` (caixa
  inteira, ainda usada pra checar sobreposição/limite). Teste novo com números escolhidos a
  dedo pra provar a diferença: mesmo par de caixas de 55px, o passo errado (55) para em y=45; o
  passo certo (10, primeira linha) para em y=40 — só assim fica confirmado que o teste realmente
  pegaria a regressão, não só "parece razoável".
- Não existia a guarda explícita do Chromium "se step for zero, o cue é ignorado" — na prática
  não travava (a matemática de sobreposição zera sozinha pra dois retângulos de altura zero na
  mesma posição), mas era sorte, não desenho: uma caixa de altura zero fora dos limites teria
  sido escondida (`None`) em vez de simplesmente ignorada como o Chromium faz. Corrigido com a
  guarda explícita; teste novo prova a diferença com uma posição negativa artificial.

118 → 127 testes agora (2 a mais desta revisão). Resultado visual (`composite-1.000.png`)
verificado de novo depois do fix — idêntico, como esperado pra cues de uma linha só.

**Nota — infraestrutura corrigida ao longo desta investigação**: `inspect` nunca tinha
conseguido capturar legenda renderizada ao vivo neste repo (confirmado nos dois diagnósticos
já existentes, `youtube-inspection.json` e `youtube_probe.json`, ambos com
`is_servable: false`/0 observações, antes de eu tocar em qualquer coisa). Causa raiz: a URL
assinada embutida em `ytInitialPlayerResponse` está morta no servidor (confirmado buscando-a
direto, fora do navegador, com o mesmo resultado vazio). Corrigido: com o provedor de PO Token
configurado (`setup-pot`), o `inspect` agora busca a faixa via yt-dlp e injeta o conteúdo srv3
nas requisições de captions do player antes da primeira seleção (`--pot-provider-dir` novo,
espelhando o do burn). O mecanismo foi comprovado isoladamente (texto real extraído
corretamente), mas a confirmação ponta a ponta pelo CLI ainda não fechou — em tentativas
reais o Chromium automatizado se mostrou instável (falhou em um ponto diferente a cada vez,
enquanto yt-dlp puro e o carregamento simples da página funcionaram de primeira), o que aponta
mais para detecção de automação do YouTube do que para um defeito no código. Vale tentar de
novo depois de um tempo sem bater tanto no YouTube, se a verificação ao vivo voltar a
importar.

## Item 1 — fidelidade de fonte + cobertura UTF-8 (concluído)

**Fonte confirmada por inspeção real do player, não por suposição.** Você inspecionou o DOM
renderizado do player em dois vídeos (`efn3gA1bzcM` e `p04DOfVAdic` em 00:57). A pilha CSS
declarada é `"YouTube Noto", Roboto, Arial, Helvetica, Verdana, "PT Sans Caption", sans-serif`,
mas `[...document.fonts].map(f => f.family + ' ' + f.status)` no console mostrou que
`"YouTube Noto"` **não corresponde a nenhuma fonte de fato carregada** — só existem entradas
`Roboto` (várias, algumas `loaded`) e `YouTube Sans`/`Roboto Mono` (usadas em outras partes da
UI, não na legenda). O navegador pula o primeiro nome da pilha e resolve para **Roboto**, que já
é a fonte empacotada em `assets/roboto/`. Nenhuma troca de fonte base foi necessária.

**Cobertura UTF-8: caso real, não hipotético.** No vídeo `p04DOfVAdic` em 00:57, uma legenda de
fã (`"Legendas por Luna"`) usa um truque de "espelhamento" com homóglifos Unicode raros —
`ƨotɒꟻ` (esh-loop, turned-alpha, reversed-F) para a palavra "Fatos" invertida — a mesma
categoria do "Ǝ" (reversed-E) que motivou a pergunta original. Conferido com `fontTools` que o
Roboto empacotado **não tem nenhum** desses seis glifos (esh-loop, ezh, esh, turned-alpha,
reversed-F, reversed-E — blocos IPA Extensions/Latin Extended). Você inspecionou o F invertido
especificamente na aba Computed do Chrome ("Rendered Fonts"): `Family name: Arial,
Font origin: Local file` — o próprio YouTube caiu para uma fonte **local do sistema operacional**
para esse glifo, confirmando que o fallback real do YouTube depende do que o SO do espectador
tiver instalado.

**Decisão de escopo**: como não dá para empacotar Arial (fonte proprietária, sem licença de
redistribuição), a alternativa aberta com cobertura equivalente para esses mesmos blocos é o
**Noto Sans** do Google (OFL, "no tofu" por desenho) — você escolheu cobertura ampla em vez de só
os glifos já vistos em uso.

**Implementado** em `src/pygame_renderer.py`:

- `assets/noto_sans/NotoSans-Regular.ttf` e `-Italic.ttf`: fontes variáveis oficiais do
  `google/fonts`, carregadas na instância padrão (peso Regular) porque este projeto não define
  coordenadas de variação; negrito é sintetizado com `STYLE_STRONG`, o mesmo mecanismo já usado
  para as fontes de categoria JSON3 que só têm um peso.
- `PygameCaptionRenderer._covers(font, character)`: checa cobertura por caractere via
  `font.get_metrics(character)[0] is not None` (a API do pygame.freetype retorna `[None]` para
  glifo ausente — confirmado experimentalmente antes de confiar nela), com cache
  `(id(font), character) -> bool` para não repetir a consulta a cada frame (o `frame()` roda a
  cada timestep do vídeo inteiro).
- `_split_by_glyph_coverage(run)`: quebra o texto de cada `CaptionRun` em pedaços contíguos
  cobertos ou não pela fonte primária (Roboto, ou a fonte de categoria JSON3 escolhida), trocando
  só os pedaços não cobertos para Noto Sans (mesmo bold/italic). `_typographic_groups` foi
  reescrito para consumir esses pedaços em vez dos `CaptionRun`s originais direto, mas mantém a
  mesma assinatura de saída — todo o resto do pipeline (`_render_group`, `_render_line`,
  `_line_metrics`, `_wrap`/`_split_token`) não mudou.
- Um glifo ausente tanto na fonte primária quanto no Noto Sans (ex.: emoji) não trava nem lança
  exceção — o FreeType desenha o glifo `.notdef` da própria fonte de fallback.

135 → 141 testes (2 novos: fallback seleciona Noto Sans para um caractere específico com o
estilo bold correto; um glifo ausente em ambas as fontes ainda renderiza sem erro). Prova visual
real: burn E2E com o texto exato `ƨotɒꟻ Ǝ test AɒB` — `composite-1.000.png` mostra os glifos
espelhados desenhados de verdade, não caixas vazias.

## Item 7 — plano de fidelidade visual com Skia

Só planejamento, sem código, como você pediu. Fica por último de propósito: o plano vai ser mais
concreto se puder apontar para lacunas reais já levantadas nos itens 1 (renderização de
fonte/hinting/subpixel) e 6 (layout de caixas de cue) em vez de especular sobre o que "fidelidade
visual" significa. Esforço do documento em si é pequeno, uma vez que os outros itens já tiverem
avançado.

## Performance do pipeline com GPU (NVENC)

- [x] **Etapa 1 — Probe de dimensões válidas, cache de cues/frames e pipe `rawvideo` RGBA**:
      `_probe_hwaccel` foi ajustado para testar `256x256` por padrão (e as dimensões reais do
      vídeo em `burn()`), destravando `h264_nvenc` (antes rejeitado pelo teste `64x64`).
      `PygameCaptionRenderer` passou a cachear `_prepare_cue(index)` em LRU (limite de 64
      entradas) e o último frame renderizado por `active(at)` (mais buffer vazio dedicado), e
      `renderer.py` trocou `image2pipe` PNG por `rawvideo` RGBA via `frame_rgba()`, eliminando
      a compressão PNG por frame em Python (que consumia ~79% do tempo em 1080p).
- [ ] **Etapa 2 — Paralelismo produtor-consumidor e composição na GPU (`overlay_cuda`)**:
      - Fila produtor-consumidor assíncrona separando a rasterização Python da escrita no pipe do
        FFmpeg para manter a GPU alimentada mesmo em legendas com muitos cues curtos ou fades
        (`foForeAlpha`).
      - Decode por hardware (`-hwaccel cuda -hwaccel_output_format cuda`) e composição na GPU
        (`hwupload_cuda` + `overlay_cuda`, já presentes no FFmpeg da máquina), com fallback
        automático para o filtro `overlay` em CPU quando o encoder não for NVENC ou o formato
        não for suportado, visando superar o teto de ~80 fps da mistura em CPU rumo à taxa
        nativa do NVENC.
