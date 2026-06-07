# Melvin AI

**Assistente virtual inteligente com visão computacional para pessoas com deficiência visual e motora**

Projeto apresentado como Trabalho de Conclusão de Curso ao Bacharelado em Ciência de Dados da **Universidade Virtual do Estado de São Paulo (UNIVESP)**.

---

## 📋 Resumo

Melvin AI é um assistente virtual de código aberto projetado para auxiliar pessoas com deficiência visual e motora a realizar tarefas cotidianas no computador. Combinando LLMs (Large Language Models), síntese e reconhecimento de voz, o Melvin interpreta a tela do usuário, compreende comandos em linguagem natural e executa ações no sistema operacional — como abrir aplicativos, navegar na web, digitar textos e gerenciar arquivos — tudo por meio de uma interface gráfica acessível ou linha de comando.

O diferencial do projeto está na integração de um agente de uso de computador (*Computer Use Agent* — CUA) alimentado por modelos de linguagem de grande escala (LLMs) com capacidade de visão, permitindo que o assistente literalmente "enxergue" a tela do usuário, identifique elementos da interface gráfica e interaja com eles por meio de cliques, digitação e atalhos de teclado.

---


O Melvin AI propõe uma alternativa: um assistente que combina modelos de IA generativa com ferramentas de visão computacional para traduzir a interface gráfica em interações acessíveis, mediadas por voz e linguagem natural. Dessa forma, o usuário pode simplesmente dizer o que deseja fazer, e o assistente executa a tarefa — reduzindo a dependência de leitores de tela tradicionais e promovendo maior autonomia digital.

---

## 🧠 Fundamentação em Ciência de Dados

O projeto se insere na interseção de múltiplas disciplinas da Ciência de Dados:

| Área | Aplicação no Projeto |
|------|---------------------|
| **Processamento de Linguagem Natural (PLN)** | Interpretação de comandos do usuário via LLMs; *prompt engineering* para ajuste de comportamento do agente |
| **Visão Computacional** | Captura e análise de screenshots; detecção de elementos de UI por modelos multimodais |
| **Reconhecimento de Fala (STT)** | Transcrição de áudio em texto utilizando Whisper (modelo *encoder-decoder* baseado em Transformers) |
| **Síntese de Voz (TTS)** | Vocalização de respostas via Piper TTS com vozes neurais em português brasileiro |
| **Agentes Autônomos** | Arquitetura de agentes com *tool-use*: o LLM decide quais ferramentas acionar com base no contexto |
| **Processamento de Áudio** | Detecção de atividade de voz (VAD) baseada em energia espectral para otimizar a transcrição |
| **Integração de Sistemas** | Orquestração de modelos de IA com o sistema operacional (gerenciamento de janelas, captura de tela, automação de UI) |

---

## 🏗️ Arquitetura

```
main.py                      ← Interface gráfica (pywebview + PyQt5)
  └── core/chat_backend.py   ← Backend: agente FastLLM com ferramentas e streaming
       ├── core/agents/autopilot.py   ← Agente de uso de computador (CUA)
       ├── core/tts.py               ← Síntese de voz (Piper TTS)
       ├── core/screenshot.py        ← Captura de tela multi-método
       ├── core/window_manager.py    ← Gerenciamento de janelas do SO
       ├── core/prompts.py           ← Engenharia de prompts do sistema
       ├── core/utils.py             ← Contexto de ambiente e SO
       └── core/bounding_boxes.py    ← Detecção e renderização de bounding boxes
```

### Componentes Principais

- **Interface gráfica**: Renderizada com pywebview (Qt/WebEngine), o frontend é uma aplicação web (`index.html`) que se comunica com o backend Python via API JavaScript bidirecional.
- **Backend do chat**: Implementado em `ChatBackend`, utiliza o framework [FastLLM](https://github.com/joao-savietto/fastllm) para orquestrar um agente com ferramentas: execução de comandos bash, resolução de problemas matemáticos, uso de computador (CUA), gerenciamento de janelas e servidores MCP externos.
- **Modelo de linguagem**: Compatível com qualquer API OpenAI-compatível (Ollama, LM Studio, OpenAI, Groq, etc.), executado localmente ou em nuvem.
- **Voz**: Reconhecimento de fala via Whisper (whisper-cpp-python, modelo `large-v3`) com detecção de atividade de voz (VAD) energética; síntese de voz via Piper TTS com vozes neurais `pt_BR-cadu-medium` e `pt_BR-faber-medium`.
- **Atalho global (push-to-listen)**: `Ctrl+Shift` aciona gravação de voz enquanto pressionado e envia o texto transcrito ao agente ao soltar.
- **Agente de uso de computador (CUA)**: Controla mouse e teclado, identifica elementos de UI por coordenadas normalizadas (0–1000), captura screenshots a cada ação e verifica o resultado visualmente antes de prosseguir.

---

## 🚀 Funcionalidades

- 💬 **Chat multimodal**: envie texto ou imagens; o assistente vê sua tela automaticamente a cada mensagem
- 🎤 **Comando por voz**: pressione `Ctrl+Shift`, fale, solte — o Melvin transcreve e responde
- 🔊 **Respostas em áudio**: streaming TTS em português brasileiro (vozes neurais)
- 🖥️ **Controle do computador**: o agente CUA pode abrir apps, navegar na web, digitar, clicar — tudo com visão da tela
- ⚙️ **Configuração flexível**: ajuste URL da API, chave, modelo, servidores MCP — tudo pela interface ou via arquivos de configuração
- 🐧🪟 **Multi-plataforma**: compatível com Linux (X11/Wayland) e Windows; captura de tela adaptável
- 🖥️**CLI com Rich**: versão de terminal com interface rica em cores e markdown (`melvin_cli.py`)

---

## 📦 Instalação

### Pré-requisitos

- Python 3.9+
- Para GUI: PyQt5 (ou GTK com `libgirepository1.0-dev`)
- Para voz: `portaudio19-dev` (Linux) para PyAudio

### Passos

```bash
# 1. Clone o repositório
git clone https://github.com/seu-usuario/melvin-ai.git
cd melvin-ai

# 2. Crie um ambiente virtual (recomendado)
python -m venv venv
source venv/bin/activate  # Linux
# ou venv\Scripts\activate  # Windows

# 3. Instale as dependências
pip install -r requirements.txt

# 4. Execute
python main.py
```

Na primeira execução, o modelo Whisper (`whisper-large-v3-f16.gguf`, ~3 GB) será baixado automaticamente. As configurações da API (URL, chave, modelo) podem ser preenchidas diretamente na interface (ícone de engrenagem) ou editando `~/.melvin/api.json`.

### Instalação alternativa do Whisper

Caso encontre erros GGML, force a instalação CPU-only:

```bash
pip uninstall whisper-cpp-python
pip install whisper-cpp-python[cpu]
```

---

## 🔧 Configuração

A configuração é armazenada em `~/.melvin/`:

| Arquivo | Descrição |
|---------|-----------|
| `api.json` | URL da API, chave e modelo (prioridade máxima) |
| `.env` | Variáveis de ambiente (fallback) |
| `mcp.json` | Servidores MCP externos |
| `chat_history.json` | Histórico de conversas |
| `whisper-large-v3-f16.gguf` | Modelo Whisper para reconhecimento de fala |

**Prioridade de configuração**: `api.json` > `.env` > padrões do código.

---

## ▶️ Uso

### Interface gráfica

```bash
python main.py
```

- Pressione `Ctrl+Shift`, fale o comando e solte para enviar
- Ou digite sua mensagem no campo de texto e pressione Enter
- A screenshot da tela é capturada automaticamente a cada mensagem
- Ative/desative captura de tela com o ícone de monitor

### Linha de comando

```bash
python melvin_cli.py
```

- Digite mensagens no terminal com formatação Rich
- Comandos especiais: `/screenshot`, `/tts`, `/clear`, `/save`, `/help`, `/quit`

---

## 🧰 Tecnologias

| Tecnologia | Função |
|------------|--------|
| [FastLLM](https://github.com/joao-savietto/fastllm) | Framework de agentes LLM com ferramentas |
| [pywebview](https://pywebview.flowrl.com/) | Interface gráfica nativa via web |
| [Whisper](https://github.com/ggerganov/whisper.cpp) | Reconhecimento de fala (STT) |
| [Piper TTS](https://github.com/rhasspy/piper) | Síntese de voz neural |
| [PyAutoGUI](https://pyautogui.readthedocs.io/) | Automação de mouse e teclado |
| [MSS](https://python-mss.readthedocs.io/) | Captura de tela rápida |
| [OpenCV](https://opencv.org/) | Processamento de imagens e bounding boxes |
| [NLTK](https://www.nltk.org/) | Tokenização de sentenças para TTS |
| [Pynput](https://pynput.readthedocs.io/) | Atalhos globais de teclado |
| [Rich](https://rich.readthedocs.io/) | Interface de terminal formatada |
| [PyAudio](https://people.csail.mit.edu/hubert/pyaudio/) | Captura de áudio em tempo real |

---

## 📚 Metodologia

O desenvolvimento do Melvin AI seguiu uma abordagem iterativa e incremental, com as seguintes etapas:

1. **Pesquisa bibliográfica**: Levantamento de tecnologias assistivas existentes, modelos de STT/TTS para português brasileiro e frameworks de agentes LLM.
2. **Projeto da arquitetura**: Definição dos componentes, fluxos de dados e interfaces entre módulos, com ênfase em baixo acoplamento e extensibilidade.
3. **Desenvolvimento do núcleo**: Implementação do backend do agente com FastLLM, integração de ferramentas (bash, CUA, gerenciamento de janelas) e sistema de prompts.
4. **Integração de voz**: Pipeline de captura de áudio → VAD → Whisper → LLM → Piper TTS, com streaming para redução de latência percebida.
5. **Interface gráfica**: Desenvolvimento do frontend em HTML/CSS/JS com Bootstrap 5, comunicação bidirecional Python↔JS e design responsivo.
6. **Agente de uso de computador**: Implementação do CUA com visão (screenshot → análise multimodal → ação), sistema de coordenadas normalizadas e verificação visual pós-ação.
7. **Testes e validação**: Testes manuais de usabilidade com foco em acessibilidade, ajuste de prompts e parâmetros dos modelos.

---

## 📁 Estrutura de Diretórios

```
melvin-ai/
├── main.py                 # Entrada da aplicação (GUI)
├── melvin_cli.py           # Versão CLI (terminal) com Rich
├── index.html              # Frontend da aplicação
├── settings.py             # Configurações e paths
├── requirements.txt        # Dependências Python
├── setup.cfg               # Configuração do flake8
├── assets/                 # Imagens e assets estáticos
├── css/                    # Folhas de estilo (Bootstrap, FontAwesome, custom)
├── js/                     # Scripts JavaScript (Bootstrap, highlight.js, marked)
├── webfonts/               # Fontes web (FontAwesome)
├── piper-tts/              # Modelos de voz Piper em português
│   ├── pt_BR-cadu-medium.onnx
│   └── pt_BR-faber-medium.onnx
├── core/                   # Núcleo da aplicação
│   ├── chat_backend.py     # Backend principal do chat
│   ├── prompts.py          # Engenharia de prompts do sistema
│   ├── tts.py              # Síntese de voz (Piper TTS)
│   ├── screenshot.py       # Captura de tela multi-método
│   ├── window_manager.py   # Gerenciamento de janelas do SO
│   ├── utils.py            # Utilitários e contexto de ambiente
│   ├── bounding_boxes.py   # Detecção e desenho de bounding boxes
│   ├── schemas.py          # Modelos Pydantic para ferramentas
│   ├── system_apps.py      # Detecção de aplicativos do sistema
│   └── agents/
│       └── autopilot.py    # Agente de uso de computador (CUA)
└── tests/
    └── test_window_manager.py
```

---

## 👨‍💻 Autor

**João Savietto**

Bacharelado em Ciência de Dados — Universidade Virtual do Estado de São Paulo (UNIVESP)

---

## 📄 Licença

Este projeto é disponibilizado como trabalho acadêmico de código aberto. Consulte o arquivo `LICENSE` para informações de uso e distribuição.

---

## 🙏 Agradecimentos

- À UNIVESP, pelo suporte e pela estrutura do curso de Ciência de Dados
- À comunidade open source, pelos projetos que tornaram este trabalho possível: Whisper, Piper TTS, FastLLM, PyAutoGUI e todos os demais
- A todos que participaram dos testes de usabilidade e forneceram feedback valioso
