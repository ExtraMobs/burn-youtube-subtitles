# Design teórico para suporte a vídeos VFR

Este documento analisa a diferença entre **quantização de timestamps por `time_base`** (já tratada) e **VFR real** (framerate variável genuíno), explica por que o pipeline atual rejeita VFR real e descreve as duas arquiteturas possíveis caso o projeto precise processar vídeos VFR no futuro.

## 1. Quantização de `time_base` vs. VFR real

Um vídeo com cadência constante pode parecer variável ao inspecionar `pts_time` se o container usar uma base de tempo grossa:

- **Quantização de container**: formatos como Matroska (`.mkv`), WebM e streams HLS VP9 do YouTube (ex.: formato `616` a `30/1`) usam `time_base = 1/1000` (1 ms). Como `1/30 s = 33,333... ms` não é inteiro em milissegundos, os PTS ficam arredondados em `33 ms` / `34 ms`, acumulando até `1 ms` de erro frente à grade ideal.
- **Preservação após remux**: ao rodar `normalize_mp4_aac()` (`ffmpeg -c:v copy`), o container MP4 pode elevar `time_base` para `1/16000` ou `1/15360`, mas os timestamps já gravados nos pacotes continuam múltiplos exatos de `1 ms`.
- **Perturbação da taxa no cabeçalho**: o arredondamento de 1 ms na duração total de um `.mkv` também pode fazer `r_frame_rate` e `avg_frame_rate` saírem levemente perturbados (ex.: `22171/739` em vez de `30/1`), o que é recuperado em `src/media.py` por `_derived_rate_candidates()` testando a taxa inteira ou NTSC mais próxima do span real dos pacotes contra a mesma grade rigorosa.
- **VFR real**: gravações de tela, capturas de smartphone ou vídeos com quedas/pausas de captura possuem intervalos genuinamente variáveis entre frames (por exemplo alternando entre 15 fps, 30 fps e 60 fps ao longo do tempo). Nesse caso, os `pts_time` não acompanham nenhuma grade `index * (1 / rate)` dentro da tolerância de quantização.

O detector em `src/media.py` (`_timestamp_quantum`, `_cfr_tolerance` e `_derived_rate_candidates`) aceita arredondamentos inevitáveis da grade do container sem abrir mão da rejeição de VFR real.

## 2. Por que o pipeline atual rejeita VFR real

Hoje, o fluxo de renderização em `src/renderer.py` e `src/media.py` assume uma grade CFR uniforme do início ao fim:

1. **`_stream_frames()`**: gera o frame `frame_number` no instante `float(Fraction(frame_number, 1) / frame_rate)` para `frame_number in range(total)`.
2. **`image2pipe` no FFmpeg**: o comando de saída declara `-f image2pipe -framerate <num>/<den> -i pipe:0`. O demuxer `image2pipe` não carrega PTS por frame — o FFmpeg atribui timestamps sintéticos espaçados exatamente de `1 / frame_rate`.
3. **Filtro `overlay`**: `[0:V:0][1:v]overlay=0:0:eof_action=pass:shortest=0:repeatlast=0:format=auto[v]` casa cada frame do vídeo `[0:V:0]` com o frame do overlay `[1:v]` por timestamp (`framesync2`). Se `[0:V:0]` for VFR e `[1:v]` for CFR constante, os overlays passam a aparecer no frame errado (adiantados ou atrasados) conforme o vídeo acelera ou desacelera, e `total` frames em `frame_rate` pode nem cobrir a duração inteira do vídeo.
4. **Invariante de projeto**: converter VFR para CFR silenciosamente altera timestamps e contagem de frames sem consentimento do usuário; por isso o comportamento padrão continua sendo rejeitar VFR explicitamente.

---

## 3. Abordagem A — Conversão explícita VFR → CFR (opt-in)

O usuário ativa explicitamente um modo de conversão (por exemplo `--vfr-mode cfr`, mantendo `--vfr-mode reject` como padrão), transformando o vídeo VFR em uma grade constante conhecida antes ou durante o `overlay`.

### Como funcionaria

- **Sinalização e detecção**: `probe_video()` identifica que os pacotes não encaixam em uma grade CFR. Quando `vfr_mode == "reject"` (padrão), lança o erro atual. Quando `vfr_mode == "cfr"`, calcula uma taxa alvo determinística (por exemplo `r_frame_rate` se válida e finita, ou `--cfr-fps`, com fallback razoável como `30/1` ou arredondamento da média) e registra em `VideoInfo` que a origem é VFR (`is_vfr=True`, `fps=target_fps`, `frame_count=None` ou calculado pela duração na taxa alvo).
- **Single-pass no `burn()` (recomendado em vez de pré-recodificar)**: inserir o filtro `fps=fps=<num>/<den>` diretamente no `[0:V:0]` dentro do `-filter_complex` antes do `overlay`:
  ```text
  [0:V:0]fps=30/1[base];[base][1:v]overlay=0:0:eof_action=pass:shortest=0:repeatlast=0:format=auto[v]
  ```
  Isso evita uma dupla recodificação lossy (H.264 → H.264 intermediário → H.264 final) e mantém o áudio sincronizado em um único passe. O `image2pipe` continua inalterado gerando `ceil(duration * target_fps)` frames na mesma grade `target_fps`.
- **Atenção em `normalize_mp4_aac()`**: no fluxo `--url`, `normalize_mp4_aac()` roda antes de `_render()` apenas para remuxar áudio/vídeo com `-c:v copy`. Se um stream baixado do YouTube fosse realmente VFR, `normalize_mp4_aac()` precisaria respeitar `vfr_mode` (permitindo remuxar sem barrar antes de `_render()`, já que `copy` preserva os PTS originais para o `burn` converter em single-pass).
- **Atenção em `--debug-time` e `--alpha-only`**:
  - `original_frame()` usa `ffmpeg -ss <at> -frames:v 1`, que já extrai pelo timestamp real do container; o frame de debug deve continuar alinhado, desde que o seek não use `-ss` impreciso antes de `-i` sem cuidado (ou aplique o mesmo filtro `fps` antes de selecionar o timestamp exato).
  - Em `--alpha-only`, não existe composição com `[0:V:0]`: o `.mkv` FFV1 gerado terá cadência CFR `target_fps`, enquanto o vídeo original do usuário continuará VFR. Isso precisa ficar explícito em aviso para quem importar os dois em um editor NLE (o NLE precisará conformar o vídeo ou a timeline para `target_fps`).

### Prós e contras

- **Prós**:
  - Baixa complexidade; reutiliza integralmente `image2pipe`, `PygameCaptionRenderer.frame(at)` e o loop de `_stream_frames`.
  - Compatível com todos os encoders (`libx264`, `h264_nvenc`, `h264_qsv`, `h264_amf`) e editores NLE, pois a saída `.mp4` é CFR padrão.
  - Em single-pass, não introduz perda de geração extra no vídeo.
- **Contras**:
  - Sempre recodifica e duplica/descarta frames do vídeo original para encaixar na grade fixa.
  - Aumenta o custo de renderização se uma gravação de tela lenta (ex.: média de 10 fps com picos de 60 fps) for convertida para 60 fps constantes.

---

## 4. Abordagem B — Renderização VFR nativa (preservação de timestamps)

O pipeline lê a lista exata de timestamps de cada frame do vídeo de entrada e gera exatamente um overlay por frame, no `pts_time` original, sem duplicar nem descartar frames.

### Como funcionaria

- **Metadados em `VideoInfo`**: `probe_video()` passaria a guardar `frame_timestamps: tuple[Fraction, ...]` (ou `pts_ticks` + `time_base`) além de `frame_count = len(timestamps)` e `fps` nominal para referência.
- **Geração por timestamp real**: `_stream_frames()` iteraria sobre `for index, pts in enumerate(info.frame_timestamps):` chamando `renderer.frame(float(pts))`. O número de frames gerados continua sendo exatamente igual ao número de frames do vídeo de origem.
- **Transporte com PTS por frame (substituindo `image2pipe`)**: `image2pipe` não suporta timestamps variáveis por frame. As duas alternativas práticas seriam:
  1. **Demuxer `ffconcat` (`-f concat`)** apontando para frames ou **pipe com container timestampado** (ex.: escrever frames PNG ou raw RGBA em um muxer leve ou sub-pipe `nut`/Matroska com PTS explícitos, ou gerar um arquivo/FIFO por frame — inviável em disco para vídeos longos).
  2. **Rawvideo/PNG encapsulado em `matroska` ou `nut` via stdin** gerado por um pequeno muxer em Python (ou um processo auxiliar `ffmpeg` alimentado por timestamp), embora escrever muxer binário do zero adicione complexidade considerável e dependa de `time_base` compatível.
- **Composição VFR no FFmpeg**:
  - Usar `-fps_mode passthrough` (substituto moderno de `-vsync passthrough`) na saída para impedir o muxer MP4 de tentar forçar CFR.
  - Garantir `settb` compatível entre `[0:V:0]` e `[1:v]` antes do `overlay` para que a comparação de PTS no `framesync2` não falhe por erro de arredondamento entre timebases distintos.
- **`--alpha-only`**: o `.mkv` FFV1 gerado teria que carregar os mesmos `pts_time` da origem (`matroska` em `1/1000` ou `time_base` fino equivalente), mantendo correspondência 1:1 com cada frame do vídeo VFR original.

### Prós e contras

- **Prós**:
  - Preserva 100% da cadência original sem duplicar nem descartar frames (útil para gravações de tela com longos trechos estáticos seguidos de movimento rápido).
  - Não exige inventar frames intermediários quando a taxa cai para 1–5 fps.
- **Contras**:
  - Complexidade significativamente maior no transporte entre Python e FFmpeg (`image2pipe` deixa de servir).
  - Fragilidade na sincronização de PTS do filtro `overlay` quando `time_base` ou arredondamentos diferem por 1 tick.
  - Encoders de hardware (`h264_nvenc`, `h264_qsv`, `h264_amf`) e editores NLE costumam ter suporte menos previsível a MP4 VFR do que a MP4 CFR.

---

## 5. Recomendação prática e mapa de impacto futuro

Se surgir demanda real por vídeos genuinamente VFR (por exemplo gravações de tela com `--video`), recomenda-se implementar primeiro a **Abordagem A (opt-in com single-pass `fps=` no `filter_complex`)**:

- Mantém o invariante atual intacto por padrão (`reject`).
- Reaproveita praticamente toda a infraestrutura de `renderer.py` e `pygame_renderer.py`.
- Entrega saída CFR previsível para reprodutores e editores NLE.

### Arquivos que seriam impactados (Abordagem A)

- **Backend**:
  - `src/models.py`: adicionar indicação opcional de origem VFR / modo em `VideoInfo` (se necessário para logs/comandos).
  - `src/media.py`: permitir retornar taxa alvo em `probe_video(..., allow_vfr=...)` e ajustar `normalize_mp4_aac()` quando usado no fluxo `--url`.
  - `src/renderer.py`: inserir `fps=<num>/<den>` em `[0:V:0]` no `_ffmpeg_command()` somente quando o vídeo de origem for VFR em modo de conversão; ajustar `original_frame()` se houver discrepância no `--debug-time`.
  - `src/main.py`: adicionar flag explícita na CLI (ex.: `--vfr-mode {reject,cfr}`, padrão `reject`, mais eventual `--cfr-fps`) e emitir aviso claro quando a conversão VFR → CFR estiver ativa.
- **Frontend Flutter (`lib/`)**:
  - `lib/models/burn_config.dart`: campo correspondente em `BurnJobConfig` e serialização em `toCliArgs()`.
  - `lib/screens/home_screen.dart`: controle opt-in na seção de vídeo/encoding (desativado por padrão).

### Critérios de verificação quando implementado

1. Gerar um vídeo VFR sintético com FFmpeg (por exemplo concatenando um trecho a 15 fps e outro a 60 fps com cue de legenda em ambos os trechos).
2. Confirmar que o modo padrão (`reject`) continua recusando o arquivo com erro explícito de VFR.
3. Confirmar que o modo opt-in gera saída CFR válida (`probe_video(output)` passa sem erros), mantendo áudio e legendas sincronizados tanto no trecho de 15 fps quanto no de 60 fps, validado com frames `original`/`overlay`/`composite`.
