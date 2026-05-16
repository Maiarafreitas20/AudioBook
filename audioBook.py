"""
AudioBook Generator — interface gráfica completa, geração paralela, sem CLI necessário.
"""

import asyncio
import re
import tempfile
import threading
from collections import Counter
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import edge_tts
from pypdf import PdfReader

DEFAULT_VOICE = "pt-BR-FranciscaNeural"
CHUNK_SIZE = 1800  # caracteres por chunk (limite seguro do edge-tts)

STOPWORDS = {
    "a", "ao", "aos", "as", "com", "como", "da", "das", "de", "dela", "dele",
    "deles", "do", "dos", "e", "é", "em", "entre", "era", "essa", "esse", "esta",
    "este", "eu", "foi", "foram", "há", "isso", "isto", "já", "la", "lhe", "mais",
    "mas", "me", "mesmo", "meu", "minha", "muito", "na", "nas", "nem", "no", "nos",
    "nós", "o", "os", "ou", "para", "pela", "pelas", "pelo", "pelos", "por", "qual",
    "que", "quem", "se", "sem", "ser", "seu", "sua", "também", "tem", "têm", "te",
    "tu", "um", "uma", "você", "vocês", "and", "are", "as", "at", "be", "by", "for",
    "from", "in", "is", "it", "of", "on", "or", "that", "the", "to", "was", "were",
}


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def clean_text(text: str) -> str:
    text = text.replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_pdf_text(pdf_path: Path) -> str:
    reader = PdfReader(str(pdf_path))
    pages = [page.extract_text() or "" for page in reader.pages]
    return clean_text("\n\n".join(pages))


def split_sentences(text: str) -> list[str]:
    chunks = re.split(r"(?<=[.!?])\s+", text)
    return [c.strip() for c in chunks if len(c.strip()) > 20]


def build_explanation(text: str) -> str:
    sentences = split_sentences(text)
    if not sentences:
        return "Não foi possível extrair conteúdo suficiente para explicar o documento."

    words = re.findall(r"[A-Za-zÀ-ÿ']{3,}", text.lower())
    filtered = [w for w in words if w not in STOPWORDS]
    if not filtered:
        return "Não foi possível gerar explicação automática do documento."

    freq = Counter(filtered)
    scored = [
        (sum(freq[w] for w in re.findall(r"[A-Za-zÀ-ÿ']{3,}", s.lower()) if w in freq), i, s)
        for i, s in enumerate(sentences)
    ]
    selected = sorted(sorted(scored, key=lambda x: x[0], reverse=True)[:5], key=lambda x: x[1])
    return clean_text(" ".join(item[2] for item in selected))


def split_into_chunks(text: str, size: int = CHUNK_SIZE) -> list[str]:
    """Divide o texto em chunks respeitando fim de frase."""
    sentences = re.split(r"(?<=[.!?])\s+", text)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        if len(current) + len(sentence) + 1 > size:
            if current:
                chunks.append(current.strip())
            current = sentence
        else:
            current = (current + " " + sentence).strip()
    if current:
        chunks.append(current.strip())
    return chunks


# ---------------------------------------------------------------------------
# Audio generation — parallel chunks
# ---------------------------------------------------------------------------

async def _chunk_to_bytes(chunk: str, voice: str) -> bytes:
    communicate = edge_tts.Communicate(chunk, voice)
    data = b""
    async for part in communicate.stream():
        if part["type"] == "audio":
            data += part["data"]
    return data


async def _generate_parallel(text: str, voice: str) -> bytes:
    chunks = split_into_chunks(text)
    results = await asyncio.gather(*[_chunk_to_bytes(c, voice) for c in chunks])
    return b"".join(results)


def generate_audiobook(pdf_path: Path, mode: str, output_file: Path, voice: str) -> None:
    raw_text = extract_pdf_text(pdf_path)
    if not raw_text:
        raise ValueError("Não foi possível extrair texto do PDF.")

    narration = raw_text if mode == "ler" else build_explanation(raw_text)
    audio_bytes = asyncio.run(_generate_parallel(narration, voice))

    output_file.write_bytes(audio_bytes)


# ---------------------------------------------------------------------------
# GUI
# ---------------------------------------------------------------------------

class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("AudioBook Generator")
        self.geometry("480x320")
        self.resizable(False, False)
        self.configure(padx=24, pady=20)

        self._pdf_path: Path | None = None
        self._voice = tk.StringVar(value=DEFAULT_VOICE)
        self._mode = tk.StringVar(value="ler")

        self._build_ui()

    def _build_ui(self) -> None:
        # PDF picker row
        tk.Label(self, text="Arquivo PDF:", anchor="w").grid(row=0, column=0, sticky="w")
        self._pdf_label = tk.Label(self, text="Nenhum arquivo selecionado", fg="gray",
                                   anchor="w", width=38)
        self._pdf_label.grid(row=0, column=1, sticky="w", pady=(0, 4))
        tk.Button(self, text="Selecionar PDF...", command=self._pick_pdf).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(0, 14))

        # Mode
        tk.Label(self, text="Modo:", anchor="w").grid(row=2, column=0, sticky="w")
        mode_frame = tk.Frame(self)
        mode_frame.grid(row=2, column=1, sticky="w")
        tk.Radiobutton(mode_frame, text="Ler completo", variable=self._mode,
                       value="ler").pack(side="left")
        tk.Radiobutton(mode_frame, text="Explicar (resumo)", variable=self._mode,
                       value="explicar").pack(side="left", padx=(10, 0))

        # Voice
        tk.Label(self, text="Voz:", anchor="w").grid(row=3, column=0, sticky="w", pady=(10, 0))
        voices = ["pt-BR-FranciscaNeural", "pt-BR-AntonioNeural",
                  "pt-PT-RaquelNeural", "pt-PT-DuarteNeural"]
        voice_box = ttk.Combobox(self, textvariable=self._voice, values=voices,
                                 state="readonly", width=30)
        voice_box.grid(row=3, column=1, sticky="w", pady=(10, 0))

        # Progress
        self._status = tk.StringVar(value="Pronto.")
        tk.Label(self, textvariable=self._status, fg="#555", anchor="w").grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(14, 4))
        self._progress = ttk.Progressbar(self, mode="indeterminate", length=420)
        self._progress.grid(row=5, column=0, columnspan=2, pady=(0, 16))

        # Generate button
        self._btn = tk.Button(self, text="Gerar Audiobook", font=("Segoe UI", 11, "bold"),
                              bg="#0078d4", fg="white", activebackground="#005fa3",
                              activeforeground="white", relief="flat", padx=12, pady=6,
                              command=self._start_generation)
        self._btn.grid(row=6, column=0, columnspan=2)

    def _pick_pdf(self) -> None:
        path = filedialog.askopenfilename(
            title="Selecionar PDF",
            filetypes=[("Arquivos PDF", "*.pdf"), ("Todos os arquivos", "*.*")]
        )
        if path:
            self._pdf_path = Path(path)
            self._pdf_label.config(text=self._pdf_path.name, fg="black")

    def _start_generation(self) -> None:
        if not self._pdf_path or not self._pdf_path.exists():
            messagebox.showerror("Erro", "Selecione um arquivo PDF válido.")
            return

        output = filedialog.asksaveasfilename(
            title="Salvar audiobook como",
            defaultextension=".mp3",
            initialfile=f"audiobook_{self._mode.get()}.mp3",
            filetypes=[("Arquivo MP3", "*.mp3")]
        )
        if not output:
            return

        self._btn.config(state="disabled")
        self._progress.start(10)
        self._status.set("Gerando audiobook... aguarde.")

        def run() -> None:
            try:
                generate_audiobook(
                    pdf_path=self._pdf_path,
                    mode=self._mode.get(),
                    output_file=Path(output),
                    voice=self._voice.get(),
                )
                self.after(0, self._on_done, output)
            except Exception as exc:
                self.after(0, self._on_error, str(exc))

        threading.Thread(target=run, daemon=True).start()

    def _on_done(self, output: str) -> None:
        self._progress.stop()
        self._btn.config(state="normal")
        self._status.set("Concluído!")
        messagebox.showinfo("Pronto", f"Audiobook gerado com sucesso!\n\n{output}")

    def _on_error(self, msg: str) -> None:
        self._progress.stop()
        self._btn.config(state="normal")
        self._status.set("Erro ao gerar.")
        messagebox.showerror("Erro", f"Falha na geração:\n{msg}")


if __name__ == "__main__":
    App().mainloop()


