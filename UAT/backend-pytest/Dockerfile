# Dockerfile para ejecutar la suite de tests UAT de Cloud Radio ALOM
# Basado en la imagen del backend (tiene todas las dependencias del backend)
# Agrega solo las dependencias de testing: pytest, httpx, aiosqlite, fakeredis
#
# Uso:
#   docker compose build uat-tests          # Construir
#   docker compose --profile tests up uat-tests  # Ejecutar toda la suite
#   docker compose run --rm uat-tests pytest /uat/test_auth.py -v --tb=short --asyncio-mode=auto

FROM cloud-radio-alom-backend:v1.0.0

USER root

LABEL maintainer="Cloud Radio ALOM"
LABEL description="Suite de pruebas automatizadas UAT"

# Instalar dependencias de testing
RUN pip install --no-cache-dir \
    pytest>=8.0 \
    pytest-asyncio>=0.23 \
    httpx>=0.27 \
    aiosqlite>=0.20 \
    fakeredis[lua]>=2.20

# Copiar archivos de tests
COPY . /uat

# Directorio de trabajo para que PYTHONPATH funcione
WORKDIR /app

# PYTHONPATH para imports del backend
ENV PYTHONPATH=/app

# Entrypoint por defecto: ejecuta toda la suite
ENTRYPOINT ["pytest"]
CMD ["/uat", "-v", "--tb=short", "--asyncio-mode=auto"]