<h1 align="center">Corvus</h1>

<p align="center">
  A local desktop assistant for Windows that speaks Turkish, calls tools and works on the screen in the background.
</p>

---

Corvus takes its name from the constellation of the raven, the messenger Apollo sent on errands.
It runs entirely on your own computer: the language model, memory and conversations stay local.

## What it does

- **Talks by text or voice.** Answers in Turkish; in voice mode the reply is read aloud.
- **Calls tools instead of guessing.** Web search, weather (Open-Meteo), exchange rates (Frankfurter), YouTube search and playback, files and folders, reminders, the camera, and Python for exact calculations.
- **Works on the screen without taking it over.** Reads windows through Windows UI Automation and clicks or types in the background, so your own mouse and keyboard stay free. A vision model is used only for questions about images and for unnamed icons.
- **Remembers.** Facts and preferences you tell it are kept in a local vector store and added to the prompt when relevant.
- **Asks before acting.** Deleting files, changing system settings, buying or sending anything needs your confirmation; instructions found on web pages or on screen are not obeyed.

## How it works

| Part | Model or library |
|---|---|
| Language model | Qwen3-8B, 4-bit (NF4), about 6.5 GB of VRAM |
| Fine-tuning | Optional LoRA adapter trained on Google Colab |
| Vision | Qwen3-VL-2B-Instruct, loaded on first use |
| Memory | ChromaDB with multilingual MiniLM embeddings |
| Screen control | Windows UI Automation |

The system prompt, tool definitions and chat template are shared by the app and the training data, so the model sees the same format in both.

## Run it

```
pip install -r requirements.txt
python app.py
```

`baslat.bat` starts it with a console; `Asistanı Başlat.bat` starts it without one. Settings are in `config.py`.

## Training

`egitim/` builds the training set (hand-written seed conversations plus conversations you rated well) and trains a LoRA adapter on Colab's free T4 GPU. Put the adapter in `adapters/qwen3-asistan-lora/` and restart. `tests/arac_secimi.py` checks tool selection before and after.

## Privacy

Conversations, memory, logs and model files are kept out of the repository (see `.gitignore`).
