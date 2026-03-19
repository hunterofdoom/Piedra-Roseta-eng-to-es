# Traductor de Audios EN a ES con IA (Local)

🚀 **Aplicación de escritorio para traducir archivos de audio de Inglés a Español de forma automática, manteniendo las voces originales y la sincronización.**

Este proyecto utiliza modelos de Inteligencia Artificial de vanguardia (completamente locales) para realizar todo el proceso: desde la detección de quién habla, la transcripción del audio, la traducción del texto y finalmente, la clonación de la voz para generar el audio en español.

---

## 🛠️ Tecnologías Empleadas

El pipeline de procesamiento funciona 100% en local (si tienes una tarjeta gráfica NVIDIA) y se compone de 4 pasos principales:

1. **Diarización (Detección de Hablantes):** `pyannote.audio` separa el audio por segmentos identificando a cada orador (Speaker A, Speaker B, etc).
2. **Transcripción (Speech-to-Text):** `faster-whisper` transcribe todo el audio hablado original en inglés.
3. **Traducción:** `Opus-MT` (Helsinki-NLP) se encarga de traducir el texto de inglés a español de manera local (con opción de respaldo en la nube via Google/DeepL).
4. **Síntesis y Clonación de Voz (TTS):** `Coqui XTTS v2` genera las nuevas voces en español clonando el tono y el timbre de las voces originales en inglés basándose en los segmentos extraídos.

Además, cuenta con un sistema de paralelización CPU/GPU: mientras la GPU genera la voz de un segmento, la CPU recorta y suaviza el audio en segundo plano para maximizar la eficiencia técnica.

---

## ⚙️ Requisitos Previos

- **Sistema Operativo:** Windows 10/11.
- **Python:** Versión `3.11.x` instalada y agregada al `PATH`.
- **Hardware (Recomendado):** Tarjeta gráfica **NVIDIA** con soporte CUDA (mínimo 6GB VRAM, ideal 8GB+). El programa también puede funcionar en CPU, pero será significativamente más lento.
- **Token de Hugging Face:** Obligatorio para descargar el modelo de Diarización (`pyannote`). Necesitas crear una cuenta gratuita en [Hugging Face](https://huggingface.co/), generar un token de acceso (Read) y aceptar las condiciones de los modelos:
  - [pyannote/speaker-diarization-3.1](https://huggingface.co/pyannote/speaker-diarization-3.1)
  - [pyannote/segmentation-3.0](https://huggingface.co/pyannote/segmentation-3.0)

---

## 📥 Instalación

El programa cuenta con un instalador automático que configurará todo por ti:

1. Clona o descarga este repositorio en tu ordenador.
2. Abre la carpeta del proyecto.
3. Haz doble clic en el archivo `TraductorAudios.bat`.
4. La primera vez que lo ejecutes, el script detectará automáticamente si falta alguna dependencia, creará un entorno virtual (`venv`), descargará `ffmpeg` si no lo tienes, e instalará todos los paquetes necesarios. Esto puede tardar bastante dependiendo de tu conexión a internet.

---

## 🎮 Cómo usar el programa

Para ejecutar el programa simplemente haz doble clic en `TraductorAudios.bat`. 

### Pestaña "Configuración" (Hacer una sola vez)
La interfaz te guiará paso a paso:
1. **Paso 1 (Carpetas):** Selecciona la carpeta donde tienes los archivos de audio originales en inglés, y la carpeta donde quieres que se guarden los audios en español.
2. **Paso 2 (Hugging Face):** Pega tu Access Token de Hugging Face.
3. **Paso 3 (Dispositivo):** Selecciona **CUDA** si tienes tarjeta de video NVIDIA para máxima velocidad. Si no, selecciona CPU.
4. **Paso 4 (Traducción):** Confirma el motor de traducción (por defecto Opus-MT local).
5. Dale a **"Guardar Configuración"**.

### Pestaña "Procesar"
1. Verás una lista con todos los archivos listos para traducir.
2. Tienes la opción de marcar **"Omitir archivos ya traducidos"** para reanudar trabajos largos fácilmente.
3. Haz clic en **"Iniciar Traducción"**.
4. ¡Y ya está! El log te irá mostrando en tiempo real los pasos que va dando (diarización, extracción, transcripción, traducción y clonación).

> **Nota importante:** La primera vez que inicies un proceso, el programa descargará automáticamente de internet los modelos de Inteligencia artificial (XTTS pesa ~2GB, Whisper varía según el modelo elegido). Dependiendo de tu conexión puede tardar un rato.

---

## 🔧 Solución de Problemas

- **El uso de GPU aparece al 0% en el Administrador de Tareas:** Esto es normal en Windows. Para ver el consumo real, pon la pestaña de rendimiento de GPU en modo **"CUDA"** o **"Compute 0"**.
- **La voz suena como un "monstruo" o con ruido ambiental raro:** En la pestaña Configuración, reduce la Temperatura del modelo XTTS (a 0.3 o menos).
- **El programa se cierra de golpe o da error de "Out of Memory":** Podrías estar excediendo la VRAM de tu gráfica. Asegúrate de cerrar otros programas que usen GPU.

---

## 📝 Licencia / Créditos

Este proyecto hace uso de:
- [Faster-Whisper](https://github.com/SYSTRAN/faster-whisper)
- [Pyannote Audio](https://github.com/pyannote/pyannote-audio)
- [Coqui TTS (XTTS v2)](https://github.com/coqui-ai/TTS)
- [Helsinki-NLP Opus-MT](https://huggingface.co/Helsinki-NLP/opus-mt-en-es)
