# 🎛️ AudioMixer Pro v1.1.0

Pequena release focada em **robustez de runtime**: o programa agora não duplica instâncias acidentalmente e se reconecta sozinho quando você troca o dispositivo de áudio do Windows.

---

## 🆕 Novidades

### 🔒 Single Instance Lock
Usa um mutex global do Windows (`CreateMutexW`) para garantir que apenas uma cópia do programa rode por vez. Se você executar o `start.bat` de novo enquanto ele já está rodando, aparece uma notificação amigável apontando pro ícone na bandeja — sem abrir uma segunda cópia.

### 🔁 Auto-rebind ao trocar dispositivo de áudio
Antes, quando você trocava o output do Windows (ex: fone → alto-falante), as sessões de áudio ficavam atreladas ao dispositivo antigo e o controle individual deixava de funcionar. Agora:

- O programa registra um **listener nativo do Windows** (`IMMNotificationClient`)
- Quando o usuário muda o dispositivo padrão, ele detecta na hora
- Limpa os caches e re-enumera todas as sessões automaticamente
- Notifica via balão do tray que o rebind foi feito

### 🔄 Botão "Reescanear" manual
Caso queira forçar o rebind por qualquer motivo (ou desabilitar o auto), o menu do tray tem um item dedicado:

- **🔁 Reescanear (rebind ao audio atual)** — limpa caches e re-enumera tudo
- **🔄 Atualizar sessões (rápido)** — refresh superficial, como antes

### 🚑 Auto-recovery em erros de sessão
Se uma operação em sessão (mudar volume, mutar) falhar porque o device foi removido, o programa dispara um rescan automático em background.

---

## ⚙️ Nova opção no config

```json
"auto_rescan_on_device_change": true
```

Defina como `false` se quiser controlar o rebind manualmente.

---

## 🐛 Correções
- `.gitignore` tinha uma aspa extra no final de uma linha

---

## 📦 Instalação (atualização da v1.0)

1. **Pare a instância atual**: execute `stop.bat`
2. Substitua os arquivos pelos da v1.1 (mantenha seu `config.json` — as opções novas serão adicionadas automaticamente)
3. Execute `start.bat`

Não é necessário reinstalar dependências (não houve mudança nos pacotes).

---

## 📋 Recomendado para todos os usuários

Os dois fixes desta versão resolvem problemas de uso prático no dia a dia. Especialmente se você usa fone + caixa de som e alterna entre eles, ou se costuma esquecer e abrir o `start.bat` mais de uma vez.
