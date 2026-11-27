# Legacy Diagnostic, Migration & Patch Scripts (`UAT/legacy-scripts`)

Esta carpeta agrupa los scripts históricos de depuración, pruebas puntuales de codificación de audio, parches y migraciones manuales que anteriormente residían en `test_UAT/`.

> [!NOTE]
> Estos scripts **no forman parte de la suite automatizada de CI/Docker** (`uat-tests` ni `playwright-tests`). Se conservan organizados como referencia técnica y herramientas de diagnóstico manual.

---

## Subcarpetas

| Subcarpeta | Contenido |
|---|---|
| `audio-diagnostics/` | Scripts de prueba de PyAV, FFmpeg, AAC/MP3 encoding, pitch, duración, formas de onda, DTMF relay y archivos `.mp3` de muestra |
| `migrations/` | Scripts puntuales de migración de columnas/tablas (`migrate_hook_columns.py`, `migrate_teasers_table.py`, `migrate_vt_columns.py`, `migrate_vt_playlist_track.py`) |
| `patches/` | Scripts históricos de parcheo (`_patch_ffmpeg.py`, `patch_main.py`, `patch_radio_engine.py`, `scratch.py`) |
