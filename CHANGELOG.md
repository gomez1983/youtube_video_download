# CHANGELOG — YT/DL Downloader Local

---

## [2.0.7] — Prioridade ao episódio em reprodução no OxeAnimes e status de retry 429

### Corrigido
- Séries do `oxeanimes.com.br` deixam de ser tratadas automaticamente como playlist de todos os episódios no pop-up da extensão: agora o download foca diretamente no episódio em reprodução capturado do player `<video>` da aba
- Removido o fallback silencioso para o primeiro episódio (`S01E01`): quando não há `<video>` ativo na aba nem parâmetro de episódio na URL, o backend retorna aviso claro pedindo para dar play antes de abrir a extensão
- Na extensão (`content.js` e `background.js`), páginas de série do OxeAnimes só acendem o ícone `ON` depois que um `<video>` real é carregado (filmes continuam detectando imediatamente pelo ID único)
- Retentativas de `HTTP 429` agora reportam o status `retrying` em tempo real na interface e na extensão (em vez de parecer travado em `0%`) e o backend registra uma linha curta de diagnóstico (`has_direct`, `direct_id`) sem expor tokens assinados
- Ao receber `not_found` do servidor após uma reinicialização, o pop-up da extensão limpa automaticamente a barra de progresso antiga e reabilita o botão de download

---

## [2.0.6] — Extrator nativo OxeAnimes, retry HTTP 429 e fallback para sites SPA/HTML5

### Adicionado
- Extrator dedicado `OxeAnimesIE` no backend (`app.py`) para filmes, episódios individuais e séries completas (`oxeanimes.com.br/watch-movie`), funcionando tanto pela extensão quanto direto na interface web sem acionar bloqueio prévio `R2_BUSY`
- Retentativa automática para `HTTP 429` respeitando `Retry-After` em servidores CDN/Cloudflare R2
- Sonda ao vivo (`PROBE_VIDEO_NOW`) na extensão do Chrome para consultar o `<video>` atual da aba no instante em que o pop-up abre

### Corrigido
- Impersonação TLS do Chrome via `curl-cffi` com cabeçalhos `Referer`/`Origin` nas chamadas do extrator `OxeAnimesIE` e fallback genérico (evita `HTTP Error 403` do Cloudflare)
- Páginas que injetam o vídeo via JavaScript (Next.js/React SPAs sem extrator dedicado no `yt-dlp`, como players `/api/stream?url=...mp4` ou manifests HLS `.m3u8`) deixam de falhar com `ERROR: Unsupported URL`: quando o `yt-dlp` não suporta a URL da página, o backend faz fallback automático para o iframe do player ou para o stream direto capturado do elemento `<video>` com o `Referer` da página
- `extension/content.js` agora filtra tags `<video>` e iframes de anúncios (`VAST`, `data:`, banners IAB), evita resolver `src=""` vazio para a própria URL da página e prioriza o player principal em reprodução/maior área
- Streams genéricos do tipo `/api/stream?url=.../133748.mp4` têm a URL interna desembrulhada automaticamente e recebem título limpo, extensão `.mp4`, miniatura e duração

---

## [2.0.5] — Correção para vídeos do YouTube com restrição de idade (EJS)

### Corrigido
- Vídeos do YouTube com restrição de idade ou autenticados por cookies deixam de falhar com `Requested format is not available`: o backend agora detecta automaticamente runtimes JavaScript instalados (`deno`, `node`, `bun`, `quickjs`) e habilita o resolvedor de desafios EJS (`yt-dlp[default]` + `remote_components: ["ejs:github"]`)
- Mensagem clara em português quando falta autenticação em vídeo com restrição de idade
- `gerenciar_servico_silencioso.ps1` agora garante a presença do pacote `yt-dlp-ejs` ao sincronizar o ambiente local

---

## [2.0.4] — Mensagem clara para links temporários

### Alterado
- Quando a origem recusa um link de mídia temporário, a interface explica o motivo em vez de exibir o link inteiro como erro
- Assinaturas e IP desses links são ocultados nas mensagens de erro, e o link deixa de ser gravado no `backend.log`

---

## [2.0.3] — Correção do aviso de conclusão

### Corrigido
- Downloads normais (vídeo e MP3) não anunciam mais "Concluído" quando apenas a primeira faixa termina: o aviso só aparece com o arquivo final pronto

---

## [2.0.2] — Correção do modo Premiere (H.264)

### Corrigido
- O arquivo `_premiere.mp4` agora é sempre H.264 + AAC (antes só trocava o container, podendo sair em AV1/VP9/Opus)
- Na resolução escolhida, dá preferência ao H.264 + AAC oferecido pela origem e copia sem perda; recodifica apenas o que for incompatível (ex.: YouTube acima de 1080p)
- Falha na conversão agora aparece na interface, inclusive em playlists, em vez de "concluído"
- A interface não anuncia mais "concluído" antes do fim da conversão, e mostra o percentual dela
- `_premiere.mp4` só aparece na pasta depois de pronto e conferido

---

## [2.0.1] — Correção da inicialização automática

### Corrigido
- Extensão ficava **Offline** (e sem seletor de pasta) após ligar o PC: o Windows recusava executar o Python de dentro do Google Drive durante o login, e o iniciador desistia na primeira falha, sem log
- O servidor silencioso agora roda de uma cópia em `%LOCALAPPDATA%\YTDL`, com ambiente Python próprio e as mesmas versões do `.venv` do projeto
- O iniciador tenta até 20 vezes, confirma a resposta em `/health` e registra tudo em `launcher.log`
- O instalador só informa sucesso quando o servidor realmente responde

### Alterado
- A extensão avisa quando o servidor está desligado, em vez de culpar o seletor de pasta/arquivo
- Após editar `app.py`/`index.html` ou atualizar o `yt-dlp`, é preciso executar `instalar_inicializacao_automatica.bat` de novo
- `remover_inicializacao_automatica.bat` também remove a cópia local do servidor

---

## [2.0.0] — Visual Material You (Google Chrome) + Instalador Automático Portável

### Adicionado
- **Visual nativo do Google Chrome (Material You)** no pop-up e ícones da extensão (`extension/`):
  - Paleta *Dark Slate Material You* alinhada ao Chrome + adaptação automática para Modo Claro (`prefers-color-scheme`) com alternância manual
  - Botões e seletor de modo em pílula (`rounded-full`), cards suaves e tipografia nativa do sistema
  - Ícones da barra redesenhados no padrão azul Material You (`#a8c7fa` / `#062e6f` quando ativo)
- **Instalador completo de 1 clique para outros PCs (`instalar_tudo_windows.bat` + `setup_completo.ps1`):**
  - Instala automaticamente Python 3 e FFmpeg via `winget` caso não existam na máquina de destino
  - Cria/recria `.venv` local, instala dependências, ativa a inicialização silenciosa e copia o caminho da extensão para a área de transferência
- **Gerador de pacote leve (`gerar_zip_para_enviar.bat`):** cria `YTDL_Instalador_Completo.zip` limpo (sem `.venv` ou downloads) pronto para envio

### Alterado
- Busca dinâmica do `ffmpeg` em `app.py` tornada 100% portável (`%LOCALAPPDATA%` + `PATH`) para funcionar em qualquer usuário do Windows

---

## [1.9.0] — Extensão Chrome/Chromium + Inicialização Silenciosa no Windows

### Adicionado
- **Extensão Manifest V3 (`extension/`)** compatível com Google Chrome, Edge, Brave, Opera e navegadores Chromium, operando em paralelo ao web app local:
  - Detecção automática de vídeos na aba ativa (YouTube, Shorts, Playlists, Instagram, TikTok, Vimeo, Globoplay, Twitch, X/Twitter e players `<video>`/embeds HTML5)
  - Ícone dinâmico na barra do navegador: cinza discreto sem vídeo e **verde-limão aceso (`ON`)** ao detectar vídeo na página
  - Pop-up expandido completo sem abrir nova aba: preview com thumbnail/título/tamanho/duração, seletor **Áudio + Vídeo** (padrão) vs **Só Áudio (MP3)**, resolução, formato, pasta de destino persistente, suporte a playlists, Premiere (H.264) e progresso contínuo em segundo plano com notificação ao concluir
  - Exportação automática opcional de cookies da sessão ativa do navegador via `chrome.cookies` (contorna bloqueio de banco de cookies do Chrome no Windows)
- **Inicialização silenciosa no Windows (`instalar_inicializacao_automatica.bat`, `remover_inicializacao_automatica.bat`, `gerenciar_servico_silencioso.ps1`):**
  - Inicia o `app.py` via `pythonw.exe` automaticamente no login do Windows sem abrir janela de console
  - Aguarda montagem da unidade do Google Drive antes de subir o servidor
- **Melhorias no backend (`app.py`):**
  - Cabeçalhos CORS seguros restritos a extensões do navegador e `localhost`/`127.0.0.1`
  - Novas rotas `/health` e `/downloads/active`
  - Suporte a `cookies_text` temporário em memória/temp do sistema (sem sujar o Google Drive) e compatibilidade com `pythonw.exe`

---

## [1.8.0] — Suporte a Download de Playlists do YouTube

### Adicionado
- Detecção automática de playlists do YouTube via extração rápida (`extract_flat`) sem lentidão ou travamentos
- Card de opções de playlist exibido dinamicamente na interface ao colar URL de playlist
- Suporte a links mistos (`watch?v=...&list=...`): seletor para baixar a playlist inteira ou apenas o vídeo isolado
- Opção para criar automaticamente uma subpasta com o nome da playlist (`output_dir/Nome_da_Playlist/01 - Titulo.mp4`)
- Numeração sequencial de faixas/vídeos na playlist (`%(playlist_index)02d - %(title)s.%(ext)s`)
- Rastreamento em tempo real do progresso de múltiplos vídeos da playlist (ex: "▶ [3/20] Título do Vídeo", contador de itens e status por vídeo)
- Compatibilidade do recurso H.264/Premiere mantida para cada vídeo processado da playlist
- Badge visual estilizado "Playlist Detectada" com contagem de vídeos

---

## [1.7.0] — Player embed e detecção dinâmica do ffmpeg

### Adicionado
- Player embed do YouTube exibido diretamente no info box para URLs `youtube.com/watch`, `youtu.be` e `youtube.com/shorts`
- Suporte a URLs curtas e Shorts do YouTube na detecção do ID do vídeo

### Alterado
- Detecção do ffmpeg substituída por busca dinâmica via glob em todas as versões Gyan.FFmpeg instaladas pelo winget — elimina necessidade de atualização manual do caminho após upgrades

### Comportamento
- Fallback automático para thumbnail quando a URL não é do YouTube (Globoplay, Instagram, TikTok etc.)

---

## [1.6.0] — Compatibilidade com Adobe Premiere

### Adicionado
- Toggle "Compatível com Premiere (H.264)" na interface
- Após o download, o app executa remux via ffmpeg com `-c copy -movflags +faststart`, gerando um arquivo `_premiere.mp4` na mesma pasta
- Status "Convertendo para Premiere..." exibido na barra de progresso durante o remux
- Caminho do ffmpeg passado diretamente ao `yt-dlp` via `ffmpeg_location`, eliminando dependência do PATH do sistema

### Corrigido
- Vídeos do Globoplay baixados em container MPEG-TS (incompatível com Premiere) agora são convertidos para MP4 real com estrutura correta

---

## [1.5.0] — Suporte a cookies via arquivo e melhoria de autenticação

### Adicionado
- Campo "Arquivo cookies.txt" com botão 📄 para abrir seletor de arquivo nativo (tkinter)
- Rota `/browse-file` no Flask para abrir o seletor de arquivo nativo do Windows
- `cookies_file` tem prioridade sobre o seletor de navegador quando ambos estão preenchidos
- Info box exibe "Requer autenticação — use cookies" quando o site bloqueia a consulta de metadados

### Corrigido
- Erro "Could not copy Chrome cookie database" contornado via exportação manual de cookies.txt

---

## [1.4.0] — Suporte a autenticação via cookies do navegador

### Adicionado
- Seletor "Cookies do navegador" (Chrome, Firefox, Edge, Brave, Opera)
- Parâmetro `cookiesfrombrowser` repassado ao `yt-dlp` nas rotas `/download` e `/info`
- Suporte a Instagram Stories e conteúdo privado via autenticação

---

## [1.3.0] — Thumbnail preview e modo claro/escuro

### Adicionado
- Thumbnail do vídeo exibida automaticamente no info box após consulta de metadados
- Botão fixo no canto superior direito para alternar entre modo escuro e claro
- Variáveis CSS para tema claro (`:root.light`)
- Transições suaves ao trocar de tema

---

## [1.2.0] — Info box e seletor de formato de container

### Adicionado
- Info box automático: exibe título, tamanho estimado e duração ao colar uma URL
- Consulta disparada 0,8s após parar de digitar, e atualizada ao trocar qualidade ou toggle de áudio
- Rota `/info` no Flask para consultar metadados via `yt-dlp` sem iniciar o download
- Seletor de formato de container: MP4, MKV, WebM, Original (sem conversão)
- MP4 definido como padrão de saída

### Alterado
- Interface reorganizada: seletores de qualidade e container na mesma linha

---

## [1.1.0] — Seletor de pasta nativo e melhorias de interface

### Adicionado
- Botão 📁 ao lado do campo "Pasta de destino" abre o seletor de pasta nativo do Windows via tkinter
- Rota `/browse-folder` no Flask integrada ao `filedialog.askdirectory`
- Caminho retornado já normalizado para o padrão Windows (`os.path.normpath`)

---

## [1.0.0] — Versão inicial

### Adicionado
- Servidor Flask (`app.py`) com rotas `/download` e `/progress/<id>`
- Interface web (`index.html`) com campo de URL, pasta de destino, seletor de qualidade e toggle de áudio MP3
- Download assíncrono em thread separada com progresso em tempo real (velocidade, ETA, percentual)
- Suporte a mais de 1000 sites via `yt-dlp`
- Extração de áudio em MP3 via ffmpeg
- Design dark com tipografia DM Mono + Syne