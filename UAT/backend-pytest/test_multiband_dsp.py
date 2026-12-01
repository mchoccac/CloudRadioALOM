"""
Fase 5 UAT tests for Multiband Broadcast Compressor & FM Presets.
Includes DSP latency micro-benchmark (< 2 ms / chunk).
"""

import time
import numpy as np
import pytest

from app.engine.dsp_processor import (
    BROADCAST_PRESETS,
    CHUNK_FRAMES,
    CHANNELS,
    MultibandCompressorEffect,
)


class TestMultibandBroadcastDSP:
    def test_multiband_compressor_benchmark_and_ceiling(self):
        effect = MultibandCompressorEffect()
        effect.enabled = True
        effect.set_params(BROADCAST_PRESETS["FM Pop/Hit"]["multiband"])

        rng = np.random.default_rng(42)
        chunk = (rng.standard_normal(CHUNK_FRAMES * CHANNELS).astype(np.float32)) * 20000.0

        # Warm-up
        for _ in range(5):
            effect.process(chunk)

        iterations = 100
        start = time.perf_counter()
        out = chunk
        for _ in range(iterations):
            out = effect.process(chunk)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        avg_ms_per_chunk = elapsed_ms / iterations

        assert out.shape == chunk.shape
        assert out.dtype == np.float32
        assert np.all(np.isfinite(out))
        ceiling = 32768.0 * (10.0 ** (-0.5 / 20.0))
        assert float(np.max(np.abs(out))) <= ceiling + 1e-2
        assert avg_ms_per_chunk < 2.0, f"Multiband DSP too slow: {avg_ms_per_chunk:.3f} ms/chunk"

    async def test_fx_presets_endpoints(self, async_client, admin_headers):
        res_list = await async_client.get("/api/settings/fx/presets", headers=admin_headers)
        assert res_list.status_code == 200
        names = {p["name"] for p in res_list.json()["presets"]}
        assert {"FM Pop/Hit", "Talk/News", "Warm Classic", "Transparent Broadcast"}.issubset(names)

        res_apply = await async_client.post(
            "/api/settings/fx/preset",
            json={"preset": "FM Pop/Hit"},
            headers=admin_headers,
        )
        assert res_apply.status_code == 200
        effects = res_apply.json()["effects"]
        mb = next((e for e in effects if e["name"] == "multiband_compressor"), None)
        assert mb is not None
        assert mb["enabled"] is True
        assert mb["params"]["preset"] == "FM Pop/Hit"

        res_dsp = await async_client.get("/api/dsp", headers=admin_headers)
        assert res_dsp.status_code == 200
        mb_db = next((e for e in res_dsp.json() if e["name"] == "multiband_compressor"), None)
        assert mb_db is not None
        assert mb_db["enabled"] is True

        # Restore defaults
        res_reset = await async_client.post("/api/settings/fx/reset", headers=admin_headers)
        assert res_reset.status_code == 200
