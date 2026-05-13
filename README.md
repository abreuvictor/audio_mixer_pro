# 🎛️ AudioMixer Pro

**Controle de áudio por categoria com detecção automática e hotkeys globais — feito para a Rise Mode Vision 01.**

---

## O que faz?

Roda silenciosamente na bandeja do sistema (system tray) e:

1. **Detecta automaticamente** todos os processos que estão emitindo áudio
2. **Classifica em categorias**: 🎮 Jogo, 🎵 Mídia, 🎙️ Comunicação, 🌐 Navegador, ⚙️ Sistema
3. **Expõe hotkeys globais** para controlar volume e mute por categoria — perfeito para mapear nas teclas da Rise Mode Vision 01

### Detecção automática de jogos via Steam

Zero configuração manual — o programa:
1. Encontra a Steam pelo registro do Windows
2. Lê o `libraryfolders.vdf` e descobre TODAS as suas bibliotecas (em todos os discos)
3. Qualquer processo cujo `.exe` esteja em `steamapps/common` vira jogo automaticamente
4. Suporta também Epic Games, Riot Games, Ubisoft, GOG (via fallback)
5. Pastas extras podem ser adicionadas em `extra_game_dirs` no config

### Auto-rebind ao trocar dispositivo de áudio (v1.1)

Quando você troca o dispositivo de saída padrão do Windows (ex: fone para alto-falante), o programa **detecta automaticamente** via API nativa do Windows e reconecta às novas sessões de áudio — sem precisar fechar e reabrir. Há também um botão **"Reescanear"** no menu do tray para forçar manualmente.

### Single Instance (v1.1)

Só permite uma instância do programa por vez. Se você abrir o `start.bat` enquanto já estiver rodando, aparece um aviso amigável apontando pro ícone na bandeja, em vez de abrir uma segunda cópia.

---

## Instalação

### Requisitos
- Windows 10/11
- Python 3.10+ (com "Add to PATH" marcado)

### Passos

1. Extraia esta pasta em um local fixo (ex: `C:\Tools\AudioMixerPro\`)
2. Execute `install.bat` como **Administrador**
3. Use `start.bat` para iniciar (silencioso, só fica na bandeja)

### Iniciar com o Windows

1. `Win+R` → `shell:startup` → Enter
2. Crie um atalho para `start.bat` nessa pasta

---

## Hotkeys padrão (Ctrl+Shift+Alt + tecla)

| Tecla | Ação |
|-------|------|
| `Ctrl+Shift+Alt + 1/2/3` | 🎮 Jogos: Vol+ / Vol- / Mute |
| `Ctrl+Shift+Alt + 4/5/6` | 🎵 Mídia: Vol+ / Vol- / Mute |
| `Ctrl+Shift+Alt + 7/8/9` | 🎙️ Comunicação: Vol+ / Vol- / Mute |
| `Ctrl+Shift+Alt + 0/-/=` | 🌐 Navegador: Vol+ / Vol- / Mute |
| `Ctrl+Shift+Alt + PgUp/PgDn/End` | 🔊 Master: Vol+ / Vol- / Mute |

A combinação `Ctrl+Shift+Alt` foi escolhida para evitar conflitos com atalhos comuns do Windows e dos navegadores.

---

## Menu do Tray

Botão direito no ícone da bandeja mostra:

- **Status por categoria** (apps ativos, volume atual, estado de mute)
- **Pastas de jogos detectadas** (submenu)
- **🔁 Reescanear (rebind ao audio atual)** — uso quando trocar dispositivo de áudio e algo não responder
- **🔄 Atualizar sessões (rápido)** — atualização superficial
- **📂 Abrir config.json** — edita configurações
- **📂 Abrir pasta de logs** — vê o `audio_mixer.log`
- **🔄 Recarregar config** — aplica mudanças do JSON sem reiniciar
- **❌ Sair**

---

## Configuração da Rise Mode Vision 01

No **Software Rise Mode Vision01 8.0**:
1. Selecione cada tecla LCD
2. Escolha a ação **Hotkey**
3. Atribua a combinação correspondente da tabela acima
4. (Opcional) Defina ícone personalizado para cada tecla

Layout sugerido para 15 teclas:

```
┌──────────┬──────────┬──────────┐
│  Tecla 1 │  Tecla 2 │  Tecla 3 │   🎮 JOGOS
│  Vol +   │  Vol -   │  Mute    │   Ctrl+Shift+Alt + 1/2/3
├──────────┼──────────┼──────────┤
│  Tecla 4 │  Tecla 5 │  Tecla 6 │   🎵 MÍDIA
│  Vol +   │  Vol -   │  Mute    │   Ctrl+Shift+Alt + 4/5/6
├──────────┼──────────┼──────────┤
│  Tecla 7 │  Tecla 8 │  Tecla 9 │   🎙️ COMUNICAÇÃO
│  Vol +   │  Vol -   │  Mute    │   Ctrl+Shift+Alt + 7/8/9
├──────────┼──────────┼──────────┤
│  Tecla 10│  Tecla 11│  Tecla 12│   🌐 NAVEGADOR
│  Vol +   │  Vol -   │  Mute    │   Ctrl+Shift+Alt + 0/-/=
├──────────┼──────────┼──────────┤
│  Tecla 13│  Tecla 14│  Tecla 15│   🔊 MASTER
│  Vol +   │  Vol -   │  Mute    │   Ctrl+Shift+Alt + PgUp/PgDn/End
└──────────┴──────────┴──────────┘
```

---

## Personalizando

### Adicionando processos ao config

```json
"custom_processes": {
    "meujogo.exe": "game",
    "meuapp.exe": "communication"
}
```

Categorias: `game`, `media`, `communication`, `browser`, `system`, `other`

### Adicionando pastas de jogos fora da Steam

```json
"extra_game_dirs": [
    "D:\\Epic Games",
    "E:\\Meus Jogos"
]
```

### Alterando hotkeys

Edite a seção `hotkeys` no `config.json`. Use o menu do tray → "Recarregar config" para aplicar.

### Desabilitando auto-rebind

```json
"auto_rescan_on_device_change": false
```

Se preferir só usar o botão manual de Reescanear.

### Passo de volume

```json
"volume_step": 5
```

---

## Scripts inclusos

| Script | Função |
|--------|--------|
| `install.bat` | Instala as dependências Python |
| `start.bat` | Inicia silencioso (só na bandeja, sem console) |
| `start_debug.bat` | Inicia com console visível (para troubleshooting) |
| `stop.bat` | Encerra o programa |

---

## Troubleshooting

| Problema | Solução |
|----------|---------|
| Hotkeys não funcionam | Rode `start.bat` como Administrador |
| Console (cmd preto) ainda aparece | Use `start.bat` (não `start_debug.bat`) |
| Jogo não detectado | Adicione o `.exe` em `custom_processes` |
| Volume parou de funcionar após trocar fone/alto-falante | Clique em **"Reescanear"** no menu do tray (na v1.1 isso é automático) |
| Erro "key not mapped" | Apague o `config.json` antigo, reinicie o programa |
| Volume não muda | O app precisa estar tocando som para aparecer nas sessões |
| Abriu várias instâncias por engano | Use `stop.bat` para matar todas, depois `start.bat` |
| Quero ver os logs | Abra `logs/audio_mixer.log` ou use `start_debug.bat` |

---

## Changelog

### v1.1
- 🆕 **Single instance lock**: impede abrir múltiplas instâncias (mutex global do Windows)
- 🆕 **Auto-rebind ao trocar dispositivo de áudio**: detecta mudança de output padrão via `IMMNotificationClient` e reconecta sozinho
- 🆕 **Botão "Reescanear"** no menu do tray para forçar rebind manual
- 🆕 **Auto-recovery**: se uma sessão morrer (device removido), faz rescan automático
- 🐛 Fix no `.gitignore` (aspas extras)

### v1.0
- Release inicial

---

## Como funciona por baixo

Usa a **Windows Core Audio API** (via `pycaw`) para acessar sessões de áudio individuais. Cada processo que toca som cria uma "audio session" — o programa lê essas sessões, identifica o processo, classifica e permite controle independente.

Hotkeys globais via `keyboard` (intercepta em nível de sistema, por isso precisa de admin).

Detecção de jogos parseia o `libraryfolders.vdf` da Steam (suporta formato antigo e novo).

A detecção de mudança de dispositivo de áudio usa `IMMNotificationClient`, uma interface COM do Windows que dispara eventos quando o usuário troca o dispositivo padrão. Single instance via `CreateMutexW` com nome global.
