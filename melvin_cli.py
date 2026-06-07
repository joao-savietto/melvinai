#!/usr/bin/env python3
"""
Melvin AI - Simple CLI Version
A command-line interface version of the Melvin AI assistant using Rich.
"""

import base64
import json
import sys
import threading
from pathlib import Path
from typing import Optional

from pynput import keyboard
from rich.console import Console
from rich.live import Live
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt, Confirm
from rich.text import Text

import settings
from core.chat_backend import ChatBackend
from core.screenshot import capture_screen_as_bytes
from core.tts import speak, StreamingTTS, _clean_text_for_tts

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

console = Console()


def print_welcome():
    """Print welcome message."""
    welcome_text = Text()
    welcome_text.append(
        "╔════════════════════════════════════════════╗\n", style="bold cyan"
    )
    welcome_text.append(
        "║       Melvin AI - Command Line Interface   ║\n", style="bold cyan"
    )
    welcome_text.append(
        "╚════════════════════════════════════════════╝\n", style="bold cyan"
    )

    console.print(welcome_text)
    console.print()
    console.print("[dim]Um assistente virtual inteligente no seu terminal.[/dim]")
    console.print()
    console.print("[bold]Comandos disponíveis:[/bold]")
    console.print("  • Digite sua mensagem e pressione Enter")
    console.print(
        "  • [yellow]screenshot[/yellow] ou [yellow]ss[/yellow] - Capturar tela e enviar"
    )
    console.print(
        "  • [yellow]history[/yellow] ou [yellow]h[/yellow] - Mostrar histórico do chat"
    )
    console.print("  • [yellow]clear[/yellow] ou [yellow]c[/yellow] - Limpar histórico")
    console.print(
        "  • [yellow]config[/yellow] ou [yellow]cfg[/yellow] - Configurar API"
    )
    console.print(
        "  • [yellow]speak[/yellow] ou [yellow]s[/yellow] - Reproduzir última resposta"
    )
    console.print(
        "  • [yellow]tts on[/yellow]/[yellow]tts off[/yellow] - Ativar/desativar TTS automático"
    )
    console.print(
        "  • [yellow]auto-ss on[/yellow]/[yellow]auto-ss off[/yellow] - Ativar/desativar screenshot automático"
    )
    console.print(
        "  • [yellow]shortcut on[/yellow]/[yellow]shortcut off[/yellow] - Ativar/desativar atalho global (Ctrl+Shift)"
    )
    console.print(
        "  • [yellow]quit[/yellow], [yellow]exit[/yellow] ou [yellow]q[/yellow] - Sair"
    )
    console.print()


def print_message(role: str, content: str) -> None:
    """Print a message with appropriate styling."""
    if role == "user":
        console.print("[bold yellow]Você:[/bold yellow]")
        console.print(f"  {content}")
    else:
        console.print("[bold green]Melvin:[/bold green]")
        console.print(Panel(Markdown(content), border_style="green"))


def capture_and_send_screenshot(chat_backend: ChatBackend) -> None:
    """Capture a screenshot and send it to the assistant."""
    console.print("[bold cyan]Capturando tela...[/bold cyan]")
    try:
        screenshot = capture_screen_as_bytes()
        base64.b64encode(screenshot).decode()

        console.print("[bold cyan]Processando imagem...[/bold cyan]")
        response = chat_backend.agent.generate(
            message="Analise esta imagem", stream=False, image=screenshot
        )

        console.print("[bold green]Melvin:[/bold green]")
        console.print(Panel(Markdown(response["content"]), border_style="green"))

    except Exception as e:
        console.print(f"[bold red]Erro ao capturar/processar tela: {e}[/bold red]")


def show_history(chat_backend: ChatBackend) -> None:
    """Display chat history."""
    try:
        history = chat_backend.load_chat_history()

        if not history:
            console.print("[dim]Nenhum histórico disponível.[/dim]")
            return

        console.print("[bold cyan]Histórico do Chat:[/bold cyan]")
        console.print()

        if isinstance(history, list):
            messages = history
        elif isinstance(history, dict):
            messages = []
            for session_msgs in history.values():
                if isinstance(session_msgs, list):
                    messages.extend(session_msgs)
        else:
            messages = []

        for i, msg in enumerate(messages[-20:], 1):  # Show last 20 messages
            role = msg.get("role", "unknown")
            content = msg.get("content", "")

            if isinstance(content, list):
                content = "\n".join(
                    item.get("text", "")
                    for item in content
                    if item.get("type") == "text"
                )

            if role == "user":
                console.print(
                    f"[yellow]{i}. Você:[/yellow] {content[:100]}{'...' if len(content) > 100 else ''}"
                )
            else:
                console.print(
                    f"[green]{i}. Melvin:[/green] {content[:100]}{'...' if len(content) > 100 else ''}"
                )

        console.print()

    except Exception as e:
        console.print(f"[bold red]Erro ao carregar histórico: {e}[/bold red]")


def clear_history(chat_backend: ChatBackend) -> None:
    """Clear chat history."""
    if Confirm.ask("[yellow]Tem certeza que deseja limpar o histórico?[/yellow]"):
        try:
            chat_backend.clear_chat_history()
            console.print("[bold green]✓ Histórico limpo com sucesso![/bold green]")
        except Exception as e:
            console.print(f"[bold red]Erro ao limpar histórico: {e}[/bold red]")
    else:
        console.print("[dim]Operação cancelada.[/dim]")


def configure_api(chat_backend: ChatBackend) -> None:
    """Configure API settings."""
    console.print("[bold cyan]Configuração da API[/bold cyan]")
    console.print()

    try:
        current_config = json.loads(chat_backend.get_api_config())
    except Exception:
        current_config = {}

    base_url = Prompt.ask(
        "Base URL",
        default=current_config.get("base_url", settings.OPENAI_BASE_URL or ""),
        show_default=True,
    )

    api_key = Prompt.ask(
        "API Key",
        default=current_config.get("api_key", settings.OPENAI_API_KEY or ""),
        password=True,
    )

    model = Prompt.ask(
        "Model",
        default=current_config.get("model", settings.OPENAI_MODEL or ""),
        show_default=True,
    )

    import json

    config = json.dumps({"base_url": base_url, "api_key": api_key, "model": model})

    try:
        result = chat_backend.save_api_config(config)
        if result == "success":
            console.print("[bold green]✓ Configuração salva com sucesso![/bold green]")
        else:
            console.print(f"[bold red]Erro ao salvar: {result}[/bold red]")
    except Exception as e:
        console.print(f"[bold red]Erro ao salvar configuração: {e}[/bold red]")


def speak_last_message(chat_backend: ChatBackend) -> None:
    """Speak the last assistant message."""
    try:
        history = chat_backend.load_chat_history()

        if not history:
            console.print("[dim]Nenhuma mensagem para reproduzir.[/dim]")
            return

        last_message = None

        if isinstance(history, list):
            last_message = next(
                (msg for msg in reversed(history) if msg.get("role") == "assistant"),
                None,
            )
        elif isinstance(history, dict):
            for session_msgs in reversed(list(history.values())):
                if isinstance(session_msgs, list):
                    last_message = next(
                        (
                            msg
                            for msg in reversed(session_msgs)
                            if msg.get("role") == "assistant"
                        ),
                        None,
                    )
                    if last_message:
                        break

        if not last_message:
            console.print("[dim]Nenhuma mensagem do assistente encontrada.[/dim]")
            return

        content = last_message.get("content", "")
        if isinstance(content, list):
            content = "\n".join(
                item.get("text", "") for item in content if item.get("type") == "text"
            )

        if content:
            console.print("[bold cyan]Reproduzindo última mensagem...[/bold cyan]")
            cleaned_content = _clean_text_for_tts(content)
            import threading

            threading.Thread(target=speak, args=(cleaned_content,), daemon=True).start()
        else:
            console.print("[dim]Mensagem vazia.[/dim]")

    except Exception as e:
        console.print(f"[bold red]Erro ao reproduzir mensagem: {e}[/bold red]")


def toggle_tts(enabled: bool) -> None:
    """Toggle TTS on/off."""
    if enabled:
        console.print("[bold green]✓ TTS automático ativado![/bold green]")
    else:
        console.print("[bold yellow]⚠ TTS automático desativado.[/bold yellow]")


def toggle_auto_screenshot(enabled: bool) -> None:
    """Toggle auto screenshot on/off."""
    if enabled:
        console.print("[bold green]✓ Screenshot automático ativado![/bold green]")
    else:
        console.print("[bold yellow]⚠ Screenshot automático desativado.[/bold yellow]")


class GlobalShortcutListener:
    """Handles global keyboard shortcuts for screenshot capture."""

    def __init__(self, chat_backend: ChatBackend, tts_enabled: bool = False):
        self.chat_backend = chat_backend
        self.tts_enabled = tts_enabled
        self.listener = None
        self.running = False

    def on_press(self, key):
        """Handle key press events."""
        try:
            if key == keyboard.Key.ctrl_l or key == keyboard.Key.ctrl_r:
                pass
        except Exception:
            pass

    def on_combo(self):
        """Handle Ctrl+Shift combo."""
        if self.running:
            console.print(
                "\n[bold cyan]⚡ Capturando screenshot via atalho...[/bold cyan]"
            )

            def capture_and_send():
                try:
                    screenshot = capture_screen_as_bytes()
                    message = "(Usuário enviou uma imagem)"
                    send_message_streaming(
                        self.chat_backend, message, screenshot, self.tts_enabled
                    )
                    console.print()
                except Exception as e:
                    console.print(
                        f"[bold red]Erro ao capturar screenshot: {e}[/bold red]"
                    )

            threading.Thread(target=capture_and_send, daemon=True).start()

    def start(self):
        """Start the global shortcut listener."""

        def on_press(key):
            try:
                modifiers = set()

                if key == keyboard.Key.ctrl_l or key == keyboard.Key.ctrl_r:
                    modifiers.add("ctrl")
                if key == keyboard.Key.shift_l or key == keyboard.Key.shift_r:
                    modifiers.add("shift")

                if "ctrl" in modifiers and "shift" in modifiers:
                    self.on_combo()
            except Exception:
                pass

        def on_release(key):
            pass

        self.listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self.listener.start()
        self.running = True
        console.print(
            "[bold green]✓ Atalho global ativado: Ctrl+Shift para screenshot[/bold green]"
        )

    def stop(self):
        """Stop the global shortcut listener."""
        self.running = False
        if self.listener:
            self.listener.stop()
            console.print("[bold yellow]⚠ Atalho global desativado.[/bold yellow]")


def send_message_streaming(
    chat_backend: ChatBackend,
    message: str,
    image_bytes: Optional[bytes] = None,
    tts_enabled: bool = False,
) -> None:
    """Send a message with streaming response."""
    full_response = ""
    streaming_tts = None

    if tts_enabled:
        streaming_tts = StreamingTTS()

    with Live(console=console, refresh_per_second=10) as live:
        try:
            for chunk in chat_backend.agent.generate(
                message=message, stream=True, image=image_bytes
            ):
                partial_content = chunk.get("partial_content", "")
                if partial_content:
                    full_response += partial_content
                    live.update(Panel(Markdown(full_response), border_style="green"))

                    if streaming_tts:
                        streaming_tts.add_chunk(partial_content)

            if streaming_tts:
                streaming_tts.finish()

        except Exception as e:
            console.print(f"[bold red]Erro ao processar mensagem: {e}[/bold red]")
            if streaming_tts:
                streaming_tts.stop()


def main():
    """Main CLI loop."""
    print_welcome()

    try:
        chat_backend = ChatBackend()
        console.print("[bold green]✓ Assistente inicializado com sucesso![/bold green]")
        console.print()

        tts_enabled = False
        auto_screenshot_enabled = False
        shortcut_listener = None

        while True:
            try:
                user_input = Prompt.ask("[yellow]Você[/yellow]").strip()

                if not user_input:
                    continue

                command = user_input.lower()

                if command in ["quit", "exit", "q"]:
                    if shortcut_listener:
                        shortcut_listener.stop()
                    console.print("[dim]Até logo! 👋[/dim]")
                    break

                elif command in ["screenshot", "ss"]:
                    capture_and_send_screenshot(chat_backend)

                elif command in ["history", "h"]:
                    show_history(chat_backend)

                elif command in ["clear", "c"]:
                    clear_history(chat_backend)

                elif command in ["config", "cfg"]:
                    configure_api(chat_backend)

                elif command in ["speak", "s"]:
                    speak_last_message(chat_backend)

                elif command.startswith("tts "):
                    tts_state = command.split()[1] if len(command.split()) > 1 else ""
                    if tts_state == "on":
                        tts_enabled = True
                        toggle_tts(True)
                        if shortcut_listener:
                            shortcut_listener.tts_enabled = True
                    elif tts_state == "off":
                        tts_enabled = False
                        toggle_tts(False)
                        if shortcut_listener:
                            shortcut_listener.tts_enabled = False
                    else:
                        console.print("[dim]Use: tts on ou tts off[/dim]")

                elif command.startswith("auto-ss "):
                    ss_state = command.split()[1] if len(command.split()) > 1 else ""
                    if ss_state == "on":
                        auto_screenshot_enabled = True
                        toggle_auto_screenshot(True)
                    elif ss_state == "off":
                        auto_screenshot_enabled = False
                        toggle_auto_screenshot(False)
                    else:
                        console.print("[dim]Use: auto-ss on ou auto-ss off[/dim]")

                elif command.startswith("shortcut "):
                    shortcut_state = (
                        command.split()[1] if len(command.split()) > 1 else ""
                    )
                    if shortcut_state == "on":
                        if shortcut_listener is None:
                            shortcut_listener = GlobalShortcutListener(
                                chat_backend, tts_enabled
                            )
                        shortcut_listener.tts_enabled = tts_enabled
                        shortcut_listener.start()
                    elif shortcut_state == "off":
                        if shortcut_listener:
                            shortcut_listener.stop()
                            shortcut_listener = None
                    else:
                        console.print("[dim]Use: shortcut on ou shortcut off[/dim]")

                else:
                    image = None
                    if auto_screenshot_enabled:
                        try:
                            image = capture_screen_as_bytes()
                        except Exception as e:
                            console.print(
                                f"[dim]⚠ Não foi possível capturar screenshot: {e}[/dim]"
                            )

                    send_message_streaming(chat_backend, user_input, image, tts_enabled)

                console.print()

            except KeyboardInterrupt:
                if shortcut_listener:
                    shortcut_listener.stop()
                    shortcut_listener = None
                console.print(
                    "\n[dim]Pressione Enter para continuar ou digite 'quit' para sair.[/dim]"
                )
                Prompt.ask("")

            except EOFError:
                if shortcut_listener:
                    shortcut_listener.stop()
                console.print("\n[dim]Até logo! 👋[/dim]")
                break

    except Exception as e:
        if shortcut_listener:
            shortcut_listener.stop()
        console.print(f"[bold red]Erro fatal: {e}[/bold red]")
        sys.exit(1)


if __name__ == "__main__":
    main()
