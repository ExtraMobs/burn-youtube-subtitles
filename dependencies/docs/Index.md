# Índice do projeto

## Estado atual

O pipeline standalone está implementado. Ele aceita vídeo/WebVTT locais ou uma URL do
YouTube com idioma, renderiza captions em um canvas RGBA do tamanho exato do vídeo e compõe
o MP4 final com FFmpeg. Chromium é opcional e participa somente do modo de inspeção.

As prioridades visuais são, nesta ordem:

1. tempo dos cues quantizado no framerate racional original;
2. posição e quebra definidas pelo WebVTT no canvas do vídeo;
3. alpha do texto e do fundo, incluindo o alpha autoral por run;
4. mudanças de categoria e tamanho de fonte vindas do JSON3, sem exigir igualdade pixel a
   pixel com Chromium.

## Navegação

- [README.md](README.md): instalação, comandos e limitações.
- [AGENTS.md](AGENTS.md): guia curto para contribuidores.
- [ROADMAP.md](ROADMAP.md): backlog organizado, decisões em aberto e próximos itens.
- [Design teórico para VFR](vfr-support-design.md): diferença entre quantização e VFR real, e opções futuras de suporte.
- [Estudo do renderer](diagnostics/reference/renderer-study.md): medições, decisões e
  evidências da gravação de referência.
- `src/webvtt.py` e `src/json3.py`: parsing WebVTT e enriquecimento JSON3; `src/captions.py`
  é só a porta de entrada (`parse_caption_data`) que combina os dois.
- `src/caption_rules.py`: regras de renderização (posição, cor, sombra, segmentação de
  texto) — sem Pygame, testável isolado.
- `src/pygame_renderer.py`: carregamento de fontes, fallback por glifo (Noto Sans quando a
  fonte principal não cobre um caractere) e rasterização RGBA de fato.
- `src/media.py` e `src/renderer.py`: metadados, sincronização e composição FFmpeg.
- `src/platforms/`: integração opcional com YouTube.

## Invariantes

Não há resolução, offset ou FPS da amostra no código de produção. FFprobe confirma dimensões,
rotação, grade CFR e número de frames; VFR é rejeitado. O áudio é copiado quando compatível,
e a saída só substitui o destino depois de concluída. A gravação
`D:\video_de_amostra.mp4` permanece imutável e seu offset é usado apenas na comparação.
O alpha autoral do JSON3 é usado diretamente; faixas sem alpha explícito respeitam seus
próprios tempos sem receber animações inferidas da amostra. Cada cue ativo é rasterizado numa
camada RGBA isolada; sua opacity afeta apenas essa camada, que depois é composta em ordem
autoral pelo operador `source-over` do Pygame. `--transparency` controla exclusivamente o
alpha padrão do fundo: o padrão `100` é invisível e `0` é opaco, sem modificar texto ou
`foForeAlpha`; `bcBackColor` vence o RGB e `boBackAlpha` positivo vence o alpha por run, enquanto
o valor zero usa a transparência da CLI.
O burn por URL preserva dois níveis da mesma faixa: WebVTT para texto/tempo/settings e JSON3
para geometria de janela, `fsFontStyle`, `szPenSize`, `foForeAlpha`, fundo e outline. As categorias de fonte usam TTFs
empacotadas e não dependem do sistema operacional. O Chromium permanece opcional e não integra
o pipeline.
