# Estudo visual e estado do renderer

## Escopo da referência

`D:\video_de_amostra.mp4` é uma gravação imutável do YouTube em tela cheia. Ela é
evidência de calibração, não configuração da ferramenta. Os frames iniciais com
recomendações foram descartados; a análise usa instantes legendados no meio da música.

| Item | Valor observado |
| --- | --- |
| Gravação do player | 1920×1080, ~60,0068 fps |
| Vídeo-fonte da amostra | 1920×816, `24000/1001` fps, 3.528 frames |
| Conteúdo na gravação | 1920×816, barras de 132 px |
| Sincronização | `referência = fonte + 0,8285 s` |

O offset pertence somente à comparação com a gravação. Os timestamps usados no burn
continuam sendo os do WebVTT.

Uma sequência de 60 fps em torno do cue `Acho` mostrou que o texto cresce aproximadamente
de 0% a 100% em 0,5 s. A coleta posterior do JSON3 confirmou essa progressão em
`foForeAlpha`, portanto o renderer usa o alpha autoral sem multiplicá-lo por outro fade.
A antiga heurística de fade foi removida também do fallback: uma faixa sem alpha explícito
agora respeita somente seus próprios tempos, sem importar animação da amostra.

## Evidência que mudou o renderer

Em 72,656–72,756 s, o VTT oficial contém um prefixo preto e apenas o sufixo
vermelho:

```text
<c.color000000><b> (Acho que sou o proble</b></c>
<c.colorEB221D><b>ma) </b></c>
```

Na gravação, o prefixo se confunde com o fundo, mas continua ocupando largura; por
isso `ma)` não é recentrado. O parser agora preserva runs, espaços, classes de cor,
negrito, itálico, sublinhado e timestamps internos. O raster tipográfico é calculado
antes de aplicar as cores, evitando diferenças de kerning na fronteira entre runs.

O arquivo possui 1.386 cues, 36 classes de cor, 1.855 trechos em negrito, 129
intervalos duplicados e até oito cues ativos simultaneamente. Em 39,120 s, os oito
cues representam camadas sobrepostas de dois grupos `Mas-`, com posições, cores e
alphas distintos. O renderer preserva todas elas, rasteriza cada cue isoladamente e
as compõe em ordem autoral. As duas formas visíveis são o resultado dessa composição,
não uma deduplicação de seis eventos.

## Pipeline implementado

1. `ffprobe` seleciona o vídeo principal, aplica rotação efetiva, lê dimensões,
   codec de áudio e candidatos racionais de framerate.
2. Os PTS de pacotes confirmam a grade CFR e a quantidade de frames; VFR é rejeitado
   explicitamente.
3. O parser transforma WebVTT/JSON em cues e runs tipados.
4. O módulo de layout interpreta o subconjunto suportado de `line`, `position`,
   `position-align`, `line-align`, `size` e `align`.
5. Pygame cria um canvas RGBA exatamente do tamanho efetivo do vídeo e reutiliza o
   PNG enquanto o conjunto de cues ativos não muda.
6. Os PNGs seguem em memória por `image2pipe`; não há sequência em disco, vídeo
   intermediário nem chroma key.
7. FFmpeg compõe o overlay, codifica H.264 e copia a primeira faixa de áudio quando
   o codec é aceito no MP4; caso contrário, converte-a para AAC.
8. O MP4 é escrito em arquivo temporário irmão e publicado somente após sucesso.

Não há largura, altura ou FPS da amostra no código de produção. A tipografia padrão
usa razões adimensionais limitadas tanto pela largura quanto pela altura; o overlay
sempre acompanha a resolução original, inclusive dimensões ímpares. Nenhum `scale`,
`pad`, `-r` ou conversão silenciosa de VFR é aplicado.

## Papel do Chromium

O comando `inspect` é opcional. O WebVTT é a fonte primária de texto, timing, quebra,
cor declarada e posição. O Chromium serve para medir o que não está definido no VTT:
fonte efetivamente resolvida, métricas CSS, padding, alpha, DOM e comportamento do
player. O burn e o download funcionam sem Playwright instalado.

Em uma auditoria isolada no Chromium gerenciado pelo Playwright, a pilha declarada
`"YouTube Noto", Roboto, Arial, Helvetica, sans-serif` resolveu o texto latino em peso 700
como `Roboto-Bold`, com `isCustomFont=true`. A página requisitou o WOFF2 de
`fonts.gstatic.com`; uma página vazia no mesmo Chromium resolveu a mesma pilha como
`Arial-BoldMT`, provando que Roboto não vem embutida no navegador. `YouTube Noto` não está
no catálogo público do Google Fonts e não foi requisitada. Por isso o renderer inclui as
quatro faces web oficiais Roboto v3.015, preservando a licença OFL e permitindo `--font`
como override.

## Evidências e limites atuais

- `youtube-near-middle-73.5285.png` e `youtube-middle-transition-30fps.png` mostram
  a transição preto/vermelho sem recentralização.
- `pygame-top-fade/composite-47.400.png` e `youtube-top-48.2285.png` motivaram o
  estudo do cue superior; o primeiro é anterior ao JSON3 e não valida o alpha atual.
- `pygame-simultaneous-fade/composite-39.120.png`,
  `youtube-simultaneous-39.9485.png` e o crop associado registram estados históricos
  usados para comparar os dois grupos simultâneos; o primeiro precede a composição
  isolada e não valida o alpha atual.
- `pygame-rgba-feasibility.png` e `pygame-rgba-composite.png` validam alpha e a
  composição FFmpeg.

Pygame/FreeType é viável para o caso pt-BR, mas não é pixel idêntico ao Skia do
Chromium. A gravação ainda mostra diferença horizontal mensurável nos grupos
simultâneos, portanto não se deve declarar equivalência pixel a pixel. As faces Roboto
empacotadas tornam a seleção tipográfica consistente entre Windows e Linux.
Ainda não são suportados `vertical`, `REGION`, ruby, bidi complexo, SAR anamórfico,
HDR/10-bit nem toda a semântica de colisão do WebVTT.

Na gravação, captions inferiores podem ficar sobre a barra preta externa ao conteúdo.
Como a saída deve manter a resolução do vídeo-fonte sem adicionar barras, o renderer conserva
o anchor na borda do canvas e o alpha do overlay; a cor composta pode variar conforme os pixels
do vídeo sob a legenda.
