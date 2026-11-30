"""
RSS Fetcher Service — Descarga e Inyección Automática de Podcasts y Noticias.

Cloud Radio ALOM
───────────────────────────────────────────────────────
Este servicio se ejecuta como un worker asíncrono dentro del ciclo de vida
(Lifespan) de FastAPI. Su función es:

  1. Recorrer los feeds RSS activos configurados en la tabla `rss_feeds`.
  2. Obtener el XML del feed vía HTTPX asíncrono.
  3. Parsear el XML con xml.etree.ElementTree para extraer el episodio más
     reciente (guid, title, enclosure url).
  4. Si el guid es nuevo (diferente a last_fetched_item_guid), descargar el
     audio por streaming (bloques de 1MB) para no saturar RAM.
  5. Limpiar el archivo anterior (retención: solo el más reciente).
  6. Indexar el nuevo audio en la tabla music_tracks usando Mutagen.
  7. Actualizar el filename del evento del scheduler vinculado.
  8. Actualizar los campos de auditoría en rss_feeds.

Timeouts estrictos:
  - Conexión: 10 segundos
  - Lectura:  60 segundos (por bloques de streaming)

Dependencias:
  - httpx (asíncrono)
  - mutagen (metadatos de audio)
  - xml.etree.ElementTree (nativo, sin librerías externas)
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional
from xml.etree import ElementTree

import httpx
from mutagen._file import File as MutagenFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_session_sync
from app.models.models import RssFeed, MusicTrack, SchedulerEventDB, FileType

logger = logging.getLogger(__name__)

# ─── Constantes ──────────────────────────────────────────────────────────

RSS_DOWNLOAD_DIR = Path(settings.audio_dir) / "rss"
RSS_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

# Timeouts estrictos (segundos)
HTTP_TIMEOUT_CONNECT = 10
HTTP_TIMEOUT_READ = 60
HTTP_TIMEOUT_TOTAL = 70

# Tamaño de bloque para streaming download (1 MB)
STREAM_CHUNK_SIZE = 1024 * 1024

# Intervalo del worker loop (segundos entre ciclos de verificación)
WORKER_POLL_INTERVAL_SEC = 60


# ─── Data Classes ────────────────────────────────────────────────────────

@dataclass
class RssItem:
    """Representa un ítem extraído de un feed RSS."""
    guid: str
    title: str = ""
    enclosure_url: Optional[str] = None
    enclosure_type: Optional[str] = None
    published: Optional[str] = None


# ═════════════════════════════════════════════════════════════════════════
#  RSS FETCHER — CLASE PRINCIPAL
# ═════════════════════════════════════════════════════════════════════════

class RssFetcher:
    """
    Servicio de descarga e inyección automática de podcasts/noticias.

    Es un singleton que se inicializa una vez y se ejecuta como worker
    asíncrono dentro del lifespan de FastAPI.

    Uso:
        fetcher = RssFetcher()
        await fetcher.process_feed(feed_entry, db_session)
        # o bien:
        await fetcher.process_all_feeds()
    """

    def __init__(self):
        self._http_client: Optional[httpx.AsyncClient] = None

    # ─── HTTP Client (lazy) ──────────────────────────────────────────

    def _get_client(self) -> httpx.AsyncClient:
        """Obtiene o crea el cliente HTTPX con timeouts estrictos."""
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    connect=HTTP_TIMEOUT_CONNECT,
                    read=HTTP_TIMEOUT_READ,
                    write=30.0,
                    pool=10.0,
                ),
                follow_redirects=True,
                limits=httpx.Limits(
                    max_keepalive_connections=5,
                    max_connections=10,
                ),
            )
        return self._http_client

    async def close(self):
        """Cierra el cliente HTTPX."""
        if self._http_client and not self._http_client.is_closed:
            await self._http_client.aclose()
            self._http_client = None

    # ─── Fetch & Parse RSS XML ───────────────────────────────────────

    async def fetch_feed_xml(self, url: str) -> Optional[str]:
        """
        Obtiene el XML de un feed RSS vía HTTP GET asíncrono.

        Args:
            url: URL del feed RSS.

        Returns:
            Contenido XML como string, o None si hay error.
        """
        client = self._get_client()
        try:
            response = await client.get(url, headers={
                "User-Agent": "CloudRadioALOM-RSSFetcher/1.0",
                "Accept": "application/rss+xml, application/xml, text/xml, */*",
            })
            response.raise_for_status()
            # Intentar detectar encoding desde Content-Type o usar UTF-8
            content_type = response.headers.get("content-type", "")
            encoding = "utf-8"
            if "charset=" in content_type:
                encoding = content_type.split("charset=")[-1].split(";")[0].strip()
            return response.content.decode(encoding, errors="replace")
        except httpx.TimeoutException as e:
            logger.warning(f"Timeout fetching RSS feed {url}: {e}")
            return None
        except httpx.HTTPStatusError as e:
            logger.warning(f"HTTP error fetching RSS feed {url}: {e.response.status_code}")
            return None
        except Exception as e:
            logger.error(f"Error fetching RSS feed {url}: {e}")
            return None

    def parse_rss_xml(self, xml_content: str) -> list[RssItem]:
        """
        Parsea XML RSS y extrae los ítems (episodios).

        Soporta RSS 2.0 estándar y Atom (parcialmente).

        Args:
            xml_content: Contenido XML del feed.

        Returns:
            Lista de RssItem ordenados por fecha descendente (más reciente primero).
        """
        items: list[RssItem] = []

        try:
            root = ElementTree.fromstring(xml_content)
        except ElementTree.ParseError as e:
            logger.error(f"Error parsing RSS XML: {e}")
            return items

        # Detectar si es RSS 2.0 o Atom
        ns = self._detect_namespace(root)

        # Buscar <item> (RSS 2.0) o <entry> (Atom)
        channel = root.find("channel")
        if channel is not None:
            # RSS 2.0
            for item_elem in channel.findall("item"):
                rss_item = self._parse_rss_item(item_elem, ns)
                if rss_item is not None:
                    items.append(rss_item)
        else:
            # Atom feed
            for entry_elem in root.findall("entry"):
                rss_item = self._parse_atom_entry(entry_elem)
                if rss_item is not None:
                    items.append(rss_item)

        # Ordenar por fecha descendente (más reciente primero)
        # Si no hay fecha, mantener orden original
        items.sort(key=lambda x: x.published or "", reverse=True)

        return items

    def _detect_namespace(self, root: ElementTree.Element) -> dict:
        """Detecta namespaces en el XML RSS."""
        ns: dict[str, str] = {}
        # Buscar namespace itunes para enclosure
        for attr, value in root.attrib.items():
            if attr.startswith("xmlns"):
                prefix = attr.split("xmlns")[-1].strip(":")
                ns[prefix] = value
        return ns

    def _parse_rss_item(self, item: ElementTree.Element, ns: dict) -> Optional[RssItem]:
        """
        Parsea un <item> de RSS 2.0.

        Busca <guid>, <title>, <enclosure>, <pubDate>.
        """
        guid_elem = item.find("guid")
        guid = guid_elem.text if guid_elem is not None else None

        title_elem = item.find("title")
        title = title_elem.text if title_elem is not None else ""

        # Si no hay guid, usar link o title como fallback
        if not guid:
            link_elem = item.find("link")
            guid = link_elem.text if link_elem is not None else title

        if not guid:
            return None

        # Buscar enclosure (audio)
        enclosure_url: Optional[str] = None
        enclosure_type: Optional[str] = None
        enclosure_elem = item.find("enclosure")
        if enclosure_elem is not None:
            enclosure_url = enclosure_elem.get("url")
            enclosure_type = enclosure_elem.get("type", "")

        # Si no hay enclosure en RSS estándar, buscar en namespace itunes
        if not enclosure_url and "itunes" in ns:
            itunes_url = item.find(f"{{{ns['itunes']}}}enclosure")
            if itunes_url is not None:
                enclosure_url = itunes_url.get("url")
                enclosure_type = "audio/mpeg"

        # pubDate
        pubdate_elem = item.find("pubDate")
        published = pubdate_elem.text if pubdate_elem is not None else None

        return RssItem(
            guid=guid.strip() if guid else "",
            title=title.strip() if title else "",
            enclosure_url=enclosure_url.strip() if enclosure_url else None,
            enclosure_type=enclosure_type.strip() if enclosure_type else None,
            published=published.strip() if published else None,
        )

    def _parse_atom_entry(self, entry: ElementTree.Element) -> Optional[RssItem]:
        """
        Parsea un <entry> de Atom.

        Busca <id>, <title>, <link rel="enclosure">, <published>.
        """
        id_elem = entry.find("id")
        guid = id_elem.text if id_elem is not None else None

        title_elem = entry.find("title")
        title = title_elem.text if title_elem is not None else ""

        if not guid:
            return None

        # Buscar link con rel="enclosure"
        enclosure_url: Optional[str] = None
        enclosure_type: Optional[str] = None
        for link in entry.findall("link"):
            rel = link.get("rel", "")
            if rel == "enclosure" or (not rel and link.get("type", "").startswith("audio/")):
                enclosure_url = link.get("href")
                enclosure_type = link.get("type", "")
                break

        published_elem = entry.find("published")
        published = published_elem.text if published_elem is not None else None

        return RssItem(
            guid=guid.strip() if guid else "",
            title=title.strip() if title else "",
            enclosure_url=enclosure_url.strip() if enclosure_url else None,
            enclosure_type=enclosure_type.strip() if enclosure_type else None,
            published=published.strip() if published else None,
        )

    # ─── Streaming Download ──────────────────────────────────────────

    async def download_audio(self, url: str, dest_path: Path) -> bool:
        """
        Descarga un archivo de audio por streaming (bloques de 1MB).

        Args:
            url: URL del archivo de audio a descargar.
            dest_path: Ruta de destino donde guardar el archivo.

        Returns:
            True si la descarga fue exitosa, False en caso contrario.
        """
        client = self._get_client()
        try:
            logger.info(f"Descargando audio: {url} → {dest_path}")
            async with client.stream("GET", url, headers={
                "User-Agent": "CloudRadioALOM-RSSFetcher/1.0",
            }) as response:
                response.raise_for_status()

                # Escribir por bloques para no saturar RAM
                total_bytes = 0
                with open(dest_path, "wb") as f:
                    async for chunk in response.aiter_bytes(STREAM_CHUNK_SIZE):
                        f.write(chunk)
                        total_bytes += len(chunk)

                logger.info(f"Descarga completada: {total_bytes} bytes → {dest_path}")
                return True

        except httpx.TimeoutException as e:
            logger.warning(f"Timeout downloading audio {url}: {e}")
            # Limpiar archivo parcial si existe
            if dest_path.exists():
                dest_path.unlink(missing_ok=True)
            return False
        except httpx.HTTPStatusError as e:
            logger.warning(f"HTTP error downloading audio {url}: {e.response.status_code}")
            if dest_path.exists():
                dest_path.unlink(missing_ok=True)
            return False
        except Exception as e:
            logger.error(f"Error downloading audio {url}: {e}")
            if dest_path.exists():
                dest_path.unlink(missing_ok=True)
            return False

    # ─── Indexación en Librería ──────────────────────────────────────

    async def index_audio_in_library(
        self,
        filepath: str,
        feed_name: str,
        episode_title: str,
        file_type_category: str,
        session: AsyncSession,
    ) -> Optional[str]:
        """
        Indexa un archivo de audio en la tabla music_tracks usando Mutagen.

        Args:
            filepath: Ruta absoluta al archivo de audio.
            feed_name: Nombre del feed RSS (se usa como artista).
            episode_title: Título del episodio.
            file_type_category: "News" o "Podcast" (para resolver file_type_id).
            session: Sesión de base de datos asíncrona.

        Returns:
            ID del track creado, o None si hay error.
        """
        file_path = Path(filepath)
        if not file_path.exists():
            logger.error(f"File not found for indexing: {filepath}")
            return None

        try:
            # Extraer metadatos con Mutagen
            audio = MutagenFile(str(file_path), easy=True)
            duration = 0.0
            bitrate = 0
            sample_rate = 0
            channels = 2

            if audio is not None:
                if hasattr(audio, "info"):
                    if hasattr(audio.info, "length"):
                        duration = float(audio.info.length)
                    if hasattr(audio.info, "bitrate"):
                        bitrate = int(audio.info.bitrate)
                    if hasattr(audio.info, "sample_rate"):
                        sample_rate = int(audio.info.sample_rate)
                    if hasattr(audio.info, "channels"):
                        channels = int(audio.info.channels)

            # Resolver file_type_id dinámicamente
            file_type_id = await self._resolve_file_type_id(session, file_type_category)

            # Crear el registro en music_tracks
            track_id = str(uuid.uuid4())
            track = MusicTrack(
                id=track_id,
                filepath=str(file_path.absolute()),
                filename=file_path.name,
                file_extension=file_path.suffix.lower(),
                file_size=file_path.stat().st_size,
                artist=feed_name,
                title=episode_title or file_path.stem,
                album=feed_name,
                genre=file_type_category,
                duration=duration,
                bitrate=bitrate,
                sample_rate=sample_rate,
                channels=channels,
                file_type_id=file_type_id,
                category="A",
                date_added=datetime.utcnow(),
                date_modified=datetime.utcnow(),
            )
            session.add(track)
            await session.flush()

            logger.info(
                f"Audio indexado en librería: id={track_id}, "
                f"artist='{feed_name}', title='{episode_title}', "
                f"duration={duration:.1f}s, type='{file_type_category}'"
            )
            return track_id

        except Exception as e:
            logger.error(f"Error indexing audio {filepath}: {e}")
            return None

    async def _resolve_file_type_id(
        self,
        session: AsyncSession,
        category: str,
    ) -> Optional[str]:
        """
        Resuelve el file_type_id para una categoría ("News" o "Podcast").

        Busca en la tabla file_types por nombre. Si no existe, retorna None
        (el track se indexa sin file_type, lo cual es válido).

        Args:
            session: Sesión de base de datos asíncrona.
            category: "News" o "Podcast".

        Returns:
            ID del FileType, o None si no se encuentra.
        """
        try:
            result = await session.execute(
                select(FileType).where(FileType.name == category).limit(1)
            )
            ft = result.scalar_one_or_none()
            if ft is not None:
                return ft.id
            logger.warning(f"FileType '{category}' no encontrado en BD. "
                           f"Se indexará sin file_type.")
            return None
        except Exception as e:
            logger.error(f"Error resolving file_type_id for '{category}': {e}")
            return None

    # ─── Limpieza de Archivo Anterior ────────────────────────────────

    async def cleanup_previous_audio(
        self,
        feed_entry: RssFeed,
        session: AsyncSession,
    ) -> None:
        """
        Elimina el archivo de audio anterior y su registro en music_tracks.

        Política de retención: solo el episodio más reciente se conserva.
        Cuando se descarga un nuevo episodio, el anterior se borra tanto
        del disco como de la base de datos.

        Args:
            feed_entry: Registro del feed RSS en BD.
            session: Sesión de base de datos asíncrona.
        """
        old_filepath = feed_entry.current_filepath
        if not old_filepath:
            return

        old_path = Path(old_filepath)
        logger.info(f"Limpiando episodio anterior: {old_filepath}")

        # 1. Eliminar registro de music_tracks
        try:
            result = await session.execute(
                select(MusicTrack).where(MusicTrack.filepath == old_filepath)
            )
            old_track = result.scalar_one_or_none()
            if old_track is not None:
                await session.delete(old_track)
                await session.flush()
                logger.info(f"Registro de track eliminado: {old_track.id}")
        except Exception as e:
            logger.warning(f"Error eliminando registro de track anterior: {e}")

        # 2. Eliminar archivo físico del disco
        try:
            if old_path.exists():
                old_path.unlink(missing_ok=True)
                logger.info(f"Archivo eliminado del disco: {old_filepath}")
        except Exception as e:
            logger.warning(f"Error eliminando archivo anterior del disco: {e}")

    # ─── Actualización del Scheduler ─────────────────────────────────

    async def update_scheduler_event(
        self,
        session: AsyncSession,
        event_id: str,
        new_filepath: str,
    ) -> bool:
        """
        Actualiza el campo filename de un evento del scheduler.

        Cuando un feed RSS está vinculado a un target_event_id, esta función
        actualiza el filename del evento para que apunte al nuevo archivo
        descargado. Así, cuando el planificador ejecute el evento, siempre
        reproducirá la versión más reciente.

        Args:
            session: Sesión de base de datos asíncrona.
            event_id: ID del evento del scheduler a actualizar.
            new_filepath: Nueva ruta del archivo de audio.

        Returns:
            True si la actualización fue exitosa.
        """
        try:
            result = await session.execute(
                select(SchedulerEventDB).where(SchedulerEventDB.id == event_id)
            )
            event = result.scalar_one_or_none()
            if event is None:
                logger.warning(
                    f"Evento del scheduler no encontrado: {event_id}. "
                    f"No se actualizará el filename."
                )
                return False

            event.filename = new_filepath
            await session.flush()
            logger.info(
                f"Evento del scheduler actualizado: id={event_id}, "
                f"name='{event.name}', filename='{new_filepath}'"
            )
            return True

        except Exception as e:
            logger.error(f"Error actualizando evento del scheduler {event_id}: {e}")
            return False

    # ─── Procesamiento Completo de un Feed ───────────────────────────

    async def process_feed(
        self,
        feed_entry: RssFeed,
        session: AsyncSession,
    ) -> dict:
        """
        Procesa un feed RSS completo: fetch → parse → comparar guid →
        descargar → limpiar anterior → indexar → actualizar scheduler.

        Args:
            feed_entry: Registro del feed RSS desde la BD.
            session: Sesión de base de datos asíncrona.

        Returns:
            Dict con resultado del procesamiento:
            {
                "status": "success" | "skipped" | "error",
                "message": "...",
                "new_episode": bool,
                "downloaded_file": Optional[str],
            }
        """
        feed_id = feed_entry.id
        feed_name = feed_entry.name
        feed_url = feed_entry.url
        old_guid = feed_entry.last_fetched_item_guid

        logger.info(f"Procesando feed RSS: '{feed_name}' (id={feed_id})")

        # ── 1. Fetch XML ─────────────────────────────────────────────
        xml_content = await self.fetch_feed_xml(feed_url)
        if xml_content is None:
            return {
                "status": "error",
                "message": f"No se pudo obtener el feed XML: {feed_url}",
                "new_episode": False,
                "downloaded_file": None,
            }

        # ── 2. Parsear XML ───────────────────────────────────────────
        items = self.parse_rss_xml(xml_content)
        if not items:
            return {
                "status": "error",
                "message": "No se encontraron ítems en el feed RSS",
                "new_episode": False,
                "downloaded_file": None,
            }

        # Tomar el ítem más reciente
        latest_item = items[0]
        logger.info(
            f"Feed '{feed_name}': {len(items)} ítems encontrados. "
            f"Último: guid='{latest_item.guid}', title='{latest_item.title}'"
        )

        # ── 3. Comparar GUID (anti-repetición) ───────────────────────
        if old_guid and latest_item.guid == old_guid:
            logger.info(
                f"Feed '{feed_name}': sin nuevos episodios "
                f"(guid='{latest_item.guid}' ya procesado)"
            )
            return {
                "status": "skipped",
                "message": "Sin nuevos episodios (guid ya procesado)",
                "new_episode": False,
                "downloaded_file": None,
            }

        # ── 4. Verificar enclosure ───────────────────────────────────
        if not latest_item.enclosure_url:
            logger.warning(
                f"Feed '{feed_name}': el ítem más reciente no tiene "
                f"enclosure de audio. guid='{latest_item.guid}'"
            )
            return {
                "status": "error",
                "message": "El ítem más reciente no tiene audio (enclosure)",
                "new_episode": False,
                "downloaded_file": None,
            }

        # ── 5. Descargar audio por streaming ─────────────────────────
        # Generar nombre de archivo: feed_name_guid_timestamp.ext
        safe_feed_name = "".join(c if c.isalnum() or c in " _-" else "_" for c in feed_name)
        safe_guid = latest_item.guid.replace("/", "_").replace(":", "_")[:64]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Determinar extensión desde Content-Type o URL
        ext = self._guess_extension(latest_item.enclosure_type, latest_item.enclosure_url)
        filename = f"{safe_feed_name}_{safe_guid}_{timestamp}{ext}"
        dest_path = RSS_DOWNLOAD_DIR / filename

        success = await self.download_audio(latest_item.enclosure_url, dest_path)
        if not success:
            return {
                "status": "error",
                "message": f"Error descargando audio: {latest_item.enclosure_url}",
                "new_episode": False,
                "downloaded_file": None,
            }

        downloaded_filepath = str(dest_path.absolute())
        logger.info(f"Audio descargado exitosamente: {downloaded_filepath}")

        # ── 6. Limpiar archivo anterior (retención) ──────────────────
        await self.cleanup_previous_audio(feed_entry, session)

        # ── 7. Indexar en librería ───────────────────────────────────
        track_id = await self.index_audio_in_library(
            filepath=downloaded_filepath,
            feed_name=feed_name,
            episode_title=latest_item.title,
            file_type_category=feed_entry.file_type,
            session=session,
        )

        # ── 8. Actualizar scheduler si está vinculado ────────────────
        if feed_entry.target_event_id:
            await self.update_scheduler_event(
                session=session,
                event_id=feed_entry.target_event_id,
                new_filepath=downloaded_filepath,
            )

        # ── 9. Actualizar campos de auditoría del feed ───────────────
        feed_entry.last_fetched_item_guid = latest_item.guid
        feed_entry.last_fetch_status = "success"
        feed_entry.last_fetch_error = None
        feed_entry.last_fetch_at = datetime.utcnow()
        feed_entry.current_filepath = downloaded_filepath
        await session.flush()

        logger.info(
            f"Feed '{feed_name}' procesado exitosamente. "
            f"Nuevo episodio: '{latest_item.title}' → {downloaded_filepath}"
        )

        return {
            "status": "success",
            "message": f"Nuevo episodio descargado: '{latest_item.title}'",
            "new_episode": True,
            "downloaded_file": downloaded_filepath,
        }

    def _guess_extension(self, mime_type: Optional[str], url: Optional[str]) -> str:
        """
        Adivina la extensión del archivo desde el MIME type o la URL.

        Args:
            mime_type: Content-Type del enclosure (ej. "audio/mpeg").
            url: URL del enclosure (puede terminar en .mp3, .wav, etc.).

        Returns:
            Extensión con punto (ej. ".mp3", ".wav"). Default: ".mp3".
        """
        # Primero intentar desde la URL
        if url:
            path_part = url.split("?")[0]  # Quitar query params
            url_ext = Path(path_part).suffix.lower()
            if url_ext in (".mp3", ".wav", ".ogg", ".flac", ".m4a", ".aac", ".opus"):
                return url_ext

        # Luego desde MIME type
        mime_map = {
            "audio/mpeg": ".mp3",
            "audio/mp3": ".mp3",
            "audio/wav": ".wav",
            "audio/x-wav": ".wav",
            "audio/ogg": ".ogg",
            "audio/flac": ".flac",
            "audio/mp4": ".m4a",
            "audio/aac": ".aac",
            "audio/x-m4a": ".m4a",
            "audio/opus": ".opus",
        }
        if mime_type:
            return mime_map.get(mime_type.lower(), ".mp3")

        return ".mp3"

    # ─── Procesar Todos los Feeds Activos ────────────────────────────

    async def process_all_feeds(self) -> list[dict]:
        """
        Itera sobre todos los feeds RSS activos y procesa cada uno.

        Returns:
            Lista de resultados de cada feed procesado.
        """
        results: list[dict] = []
        session_maker = get_session_sync()

        async with session_maker() as session:
            try:
                # Obtener todos los feeds habilitados
                result = await session.execute(
                    select(RssFeed).where(RssFeed.enabled == True)  # noqa: E712
                )
                feeds = result.scalars().all()

                if not feeds:
                    logger.debug("No hay feeds RSS activos para procesar")
                    return results

                logger.info(f"Procesando {len(feeds)} feeds RSS activos...")

                for feed_entry in feeds:
                    try:
                        feed_result = await self.process_feed(feed_entry, session)
                        results.append({
                            "feed_id": feed_entry.id,
                            "feed_name": feed_entry.name,
                            **feed_result,
                        })
                    except Exception as e:
                        logger.error(
                            f"Error procesando feed '{feed_entry.name}': {e}"
                        )
                        # Actualizar estado de error en BD
                        feed_entry.last_fetch_status = "error"
                        feed_entry.last_fetch_error = str(e)[:500]
                        feed_entry.last_fetch_at = datetime.utcnow()
                        await session.flush()

                        results.append({
                            "feed_id": feed_entry.id,
                            "feed_name": feed_entry.name,
                            "status": "error",
                            "message": str(e),
                            "new_episode": False,
                            "downloaded_file": None,
                        })

                await session.commit()
                logger.info(f"Procesamiento de feeds completado: "
                            f"{len(results)} feeds procesados")

            except Exception as e:
                await session.rollback()
                logger.error(f"Error en process_all_feeds: {e}")
            finally:
                await session.close()

        return results

    # ─── Procesar un Feed Específico por ID ──────────────────────────

    async def process_feed_by_id(self, feed_id: str) -> Optional[dict]:
        """
        Procesa un feed RSS específico por su ID (útil para "check-now").

        Args:
            feed_id: UUID del feed RSS a procesar.

        Returns:
            Dict con resultado, o None si el feed no existe.
        """
        session_maker = get_session_sync()
        async with session_maker() as session:
            try:
                result = await session.execute(
                    select(RssFeed).where(RssFeed.id == feed_id)
                )
                feed_entry = result.scalar_one_or_none()

                if feed_entry is None:
                    logger.warning(f"Feed RSS no encontrado: {feed_id}")
                    return None

                feed_result = await self.process_feed(feed_entry, session)
                await session.commit()

                return {
                    "feed_id": feed_entry.id,
                    "feed_name": feed_entry.name,
                    **feed_result,
                }

            except Exception as e:
                await session.rollback()
                logger.error(f"Error procesando feed {feed_id}: {e}")
                return {
                    "feed_id": feed_id,
                    "feed_name": "Unknown",
                    "status": "error",
                    "message": str(e),
                    "new_episode": False,
                    "downloaded_file": None,
                }
            finally:
                await session.close()


# ═════════════════════════════════════════════════════════════════════════
#  WORKER ASÍNCRONO (para ejecutar en Lifespan)
# ═════════════════════════════════════════════════════════════════════════

_rss_fetcher_instance: Optional[RssFetcher] = None


def get_rss_fetcher() -> RssFetcher:
    """Obtiene o crea la instancia singleton del RssFetcher."""
    global _rss_fetcher_instance
    if _rss_fetcher_instance is None:
        _rss_fetcher_instance = RssFetcher()
    return _rss_fetcher_instance


async def rss_fetcher_worker():
    """
    Worker asíncrono que se ejecuta en segundo plano dentro del lifespan.

    Cada WORKER_POLL_INTERVAL_SEC segundos, verifica qué feeds necesitan
    actualización según su check_interval_minutes y los procesa.

    Este worker se lanza con asyncio.create_task() en main.py y se
    cancela en el shutdown.
    """
    fetcher = get_rss_fetcher()
    logger.info(
        f"RSS Fetcher worker iniciado. "
        f"Intervalo de verificación: {WORKER_POLL_INTERVAL_SEC}s"
    )

    while True:
        try:
            await asyncio.sleep(WORKER_POLL_INTERVAL_SEC)
            await fetcher.process_all_feeds()
        except asyncio.CancelledError:
            logger.info("RSS Fetcher worker cancelado")
            await fetcher.close()
            break
        except Exception as e:
            logger.error(f"Error en RSS Fetcher worker: {e}")
            await asyncio.sleep(WORKER_POLL_INTERVAL_SEC)


def parse_text_headlines_from_xml(xml_text: str, max_items: int = 3) -> list[str]:
    """Parse headlines from an RSS 2.0 or Atom XML feed (text-only feeds supported)."""
    import html
    import re
    import xml.etree.ElementTree as ET

    if not xml_text or not xml_text.strip():
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []

    def _clean(raw: Optional[str]) -> str:
        if not raw:
            return ""
        text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
        return re.sub(r"\s+", " ", text).strip()

    headlines: list[str] = []
    # RSS 2.0: channel/item/title
    for item in root.findall(".//channel/item"):
        t_el = item.find("title")
        t = _clean("".join(t_el.itertext()) if t_el is not None else "")
        if t:
            headlines.append(t)
        if len(headlines) >= max_items:
            return headlines

    # Atom: entry/title (with or without namespace)
    atom_ns = "{http://www.w3.org/2005/Atom}"
    entries = root.findall(f".//{atom_ns}entry") or root.findall(".//entry")
    for entry in entries:
        t_el = entry.find(f"{atom_ns}title")
        if t_el is None:
            t_el = entry.find("title")
        t = _clean("".join(t_el.itertext()) if t_el is not None else "")
        if t:
            headlines.append(t)
        if len(headlines) >= max_items:
            break
    return headlines


async def fetch_text_headlines(feed_url: str, max_items: int = 3) -> list[str]:
    """Fetch and parse headlines from a text RSS/Atom feed with anti-SSRF protection."""
    import httpx
    from app.api.rss import _validate_rss_url_safe

    _validate_rss_url_safe(feed_url)
    timeout = httpx.Timeout(connect=10.0, read=20.0, write=10.0, pool=5.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        resp = await client.get(feed_url, headers={"User-Agent": "CloudRadioALOM/2.3"})
        resp.raise_for_status()
        return parse_text_headlines_from_xml(resp.text, max_items=max_items)
