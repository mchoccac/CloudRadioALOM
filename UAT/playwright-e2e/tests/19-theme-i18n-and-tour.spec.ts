import { test, expect } from '@playwright/test';
import { loginAsAdmin } from '../helpers/auth';

test.describe('Fase 6: Studio UX Bar (Theme, i18n, Guided Tour)', () => {
  test('should toggle Dark/Light theme, switch ES/EN language, and navigate Getting Started tour', async ({ page }) => {
    const consoleErrors: string[] = [];
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });

    await loginAsAdmin(page);

    // 1. Toggle Dark -> Light and verify real computed CSS colors + persistence on reload
    const themeBtn = page.getByTestId('theme-toggle-btn');
    await expect(themeBtn).toBeVisible({ timeout: 10_000 });
    await expect(page.locator('html')).toHaveClass(/dark/);

    const darkBodyBg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    expect(darkBodyBg).toBe('rgb(11, 13, 17)');

    await themeBtn.click();
    await expect(page.locator('html')).toHaveClass(/light/);

    const lightColors = await page.evaluate(() => {
      const bodyStyle = getComputedStyle(document.body);
      const htmlStyle = getComputedStyle(document.documentElement);
      const header = document.querySelector('header');
      const deck = document.querySelector('[data-testid="now-playing-deck"], .bg-studio-deck-bg');
      return {
        bodyBg: bodyStyle.backgroundColor,
        bodyText: bodyStyle.color,
        colorScheme: htmlStyle.colorScheme,
        accentRgb: htmlStyle.getPropertyValue('--studio-accent-rgb').trim(),
        headerBg: header ? getComputedStyle(header).backgroundColor : '',
        deckBg: deck ? getComputedStyle(deck).backgroundColor : '',
      };
    });
    expect(lightColors.bodyBg).toBe('rgb(241, 245, 249)');
    expect(lightColors.bodyText).toBe('rgb(15, 23, 42)');
    expect(lightColors.colorScheme).toBe('light');
    expect(lightColors.accentRgb).toBe('14 116 144');
    expect(lightColors.headerBg).toBe('rgb(255, 255, 255)');
    if (lightColors.deckBg) {
      expect(lightColors.deckBg).toBe('rgb(255, 255, 255)');
    }

    await page.reload();
    await expect(page.locator('html')).toHaveClass(/light/, { timeout: 10_000 });
    const reloadedBodyBg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    expect(reloadedBodyBg).toBe('rgb(241, 245, 249)');

    // Restore dark theme
    await page.getByTestId('theme-toggle-btn').click();
    await expect(page.locator('html')).toHaveClass(/dark/);
    const restoredBodyBg = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
    expect(restoredBodyBg).toBe('rgb(11, 13, 17)');

    // 2. Switch language EN -> ES -> verify full UI translation + persistence -> EN
    const langBtn = page.getByTestId('lang-toggle-btn');
    await langBtn.click();
    await expect(page.locator('html')).toHaveAttribute('lang', 'es');
    await expect(page.getByText('CONECTADO', { exact: true })).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText('DECK AL AIRE', { exact: true })).toBeVisible();
    await expect(page.getByText(/CART WALL \(JINGLES\)/i)).toBeVisible();
    await expect(page.getByText(/PROGRAMADOR/i)).toBeVisible();
    await expect(page.getByRole('button', { name: 'BIBLIOTECA', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: /LOCUCIONES/i })).toBeVisible();
    await expect(page.getByRole('button', { name: /AVANCES/i })).toBeVisible();
    await expect(page.getByTestId('tour-launch-btn')).toContainText('Iniciar recorrido');

    // Open Settings popover in ES and check translated items + Batch A panels
    await page.locator('[data-tour="settings-menu"]').click();
    await expect(page.getByRole('button', { name: /Transmisión Icecast/i })).toBeVisible();
    await page.getByRole('button', { name: /Auto-DJ/i }).click();
    await expect(page.getByText('Parámetros del Generador')).toBeVisible();
    await page.getByTitle('Cerrar', { exact: true }).click();

    await page.locator('[data-tour="settings-menu"]').click();
    await page.getByRole('button', { name: /Efectos FX/i }).click();
    await expect(page.getByText('📻 Presets FM de Emisión')).toBeVisible();
    await expect(page.getByText('Ganancia', { exact: true })).toBeVisible();
    await expect(page.getByText('Compresor', { exact: true })).toBeVisible();
    await page.getByTitle('Cerrar', { exact: true }).click();

    await page.locator('[data-tour="settings-menu"]').click();
    await page.getByRole('button', { name: /Crossfades/i }).click();
    await expect(page.getByRole('button', { name: 'Restaurar Valores por Defecto' })).toBeVisible();
    await expect(page.getByText('Excepciones por Tipo de Archivo')).toBeVisible();
    await expect(page.getByText('Acerca del Crossfade')).toBeVisible();
    await page.getByTitle('Cerrar', { exact: true }).click();

    // Open Batch B Settings panels in ES and verify translation
    await page.locator('[data-tour="settings-menu"]').click();
    await page.getByRole('button', { name: /Transmisión Icecast/i }).click();
    await expect(page.getByText('Interruptor Principal')).toBeVisible();
    await expect(page.getByText('Metadatos del Stream')).toBeVisible();
    await page.getByTitle('Cerrar', { exact: true }).click();

    await page.locator('[data-tour="settings-menu"]').click();
    await page.getByRole('button', { name: /Controladores/i }).click();
    await expect(page.getByText(/Web MIDI y Teclas de Estudio/i)).toBeVisible();
    await expect(page.getByText('Reproducir / Pausar')).toBeVisible();
    await expect(page.getByText('Siguiente Pista')).toBeVisible();
    await page.getByTitle('Cerrar', { exact: true }).click();

    await page.locator('[data-tour="settings-menu"]').click();
    await page.getByRole('button', { name: /Hora y Temperatura/i }).click();
    await expect(page.getByText('Habilitar Locutor de Hora y Temperatura')).toBeVisible();
    await expect(page.getByText('Cómo Funciona')).toBeVisible();
    await page.getByTitle('Cerrar', { exact: true }).click();

    await page.locator('[data-tour="settings-menu"]').click();
    await page.getByRole('button', { name: /Solución de Problemas/i }).click();
    await expect(page.getByText('Limpiar Caché del Navegador (LocalStorage)')).toBeVisible();
    await page.getByTitle('Cerrar', { exact: true }).click();

    await page.locator('[data-tour="settings-menu"]').click();
    await page.getByRole('button', { name: /Reportes y Auditoría/i }).click();
    await expect(page.getByRole('button', { name: '📋 Reproducción' })).toBeVisible();
    await expect(page.getByText('Reportes de Reproducción')).toBeVisible();
    await expect(page.getByText('Panel de Estadísticas')).toBeVisible();
    await expect(page.getByRole('button', { name: '📡 Audiencia y S3' })).toBeVisible();
    await page.getByTitle('Cerrar', { exact: true }).click();

    await page.locator('[data-tour="settings-menu"]').click();
    await page.getByRole('button', { name: /Grabaciones del Stream/i }).click();
    await expect(page.getByText('Ajustes de Codificación')).toBeVisible();
    await page.getByTitle('Cerrar', { exact: true }).click();

    // Open Scheduler Add Event Modal in ES and verify modal translation
    await page.getByRole('button', { name: '+ Agregar' }).click();
    await expect(page.getByText('Programar Evento')).toBeVisible();
    await expect(page.getByText('Nombre del Evento')).toBeVisible();
    await expect(page.getByText('Tipo de Disparo')).toBeVisible();
    await page.getByRole('button', { name: 'Cancelar' }).click();

    // Open Admin Panel in ES and verify translation
    await page.getByTitle('Panel de Administración').click();
    await expect(page.getByText('Autenticación Requerida')).toBeVisible();
    await page.getByRole('button', { name: 'Usuarios' }).click();
    await expect(page.getByRole('button', { name: '+ Crear Usuario' })).toBeVisible();
    await page.getByTitle('Cerrar', { exact: true }).click();

    // Switch to BIBLIOTECA in ES and verify table headers
    await page.getByRole('button', { name: 'BIBLIOTECA', exact: true }).click();
    await expect(page.getByPlaceholder(/Buscar por artista/i)).toBeVisible();

    // Reload and verify ES persists
    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('lang', 'es', { timeout: 10_000 });
    await expect(page.getByText('CONECTADO', { exact: true })).toBeVisible();

    // Restore EN
    await page.getByTestId('lang-toggle-btn').click();
    await expect(page.locator('html')).toHaveAttribute('lang', 'en');
    await expect(page.getByRole('button', { name: 'LIBRARY', exact: true })).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText('CONNECTED', { exact: true })).toBeVisible();

    // 3. Open Getting Started Tour, verify Spotlight & Tooltip move across targets and auto-expand/switch panels
    // Collapse side panels first to verify auto-expansion during the tour
    const collapseBtn = page.getByTestId('toggle-panels-btn');
    await collapseBtn.click();

    await page.getByTestId('tour-launch-btn').click();
    const tour = page.getByTestId('getting-started-tour');
    const spotlight = page.getByTestId('tour-spotlight');
    const tooltip = page.getByTestId('tour-tooltip');

    await expect(tour).toBeVisible();
    await expect(spotlight).toBeVisible();
    await expect(tooltip).toBeVisible();
    await expect(tour.getByText(/Step 1 of 6/i)).toBeVisible();

    const step1Box = await spotlight.boundingBox();
    expect(step1Box).not.toBeNull();

    // Step 2: Playlist Queue
    await tour.getByRole('button', { name: 'Next' }).click();
    await expect(tour.getByText(/Step 2 of 6/i)).toBeVisible();
    await expect(spotlight).toHaveAttribute('data-step', '1');
    await expect.poll(async () => {
      const box = await spotlight.boundingBox();
      return Math.abs((box?.y ?? 0) - (step1Box?.y ?? 0));
    }, { timeout: 5_000 }).toBeGreaterThan(20);

    // Step 3: Cart Wall (should auto-expand left panel)
    await tour.getByRole('button', { name: 'Next' }).click();
    await expect(tour.getByText(/Step 3 of 6/i)).toBeVisible();
    await expect(page.locator('[data-tour="cart-wall"]')).toBeVisible();
    await expect(spotlight).toHaveAttribute('data-step', '2');

    // Step 4: Music Library (should auto-switch center tab to LIBRARY)
    await tour.getByRole('button', { name: 'Next' }).click();
    await expect(tour.getByText(/Step 4 of 6/i)).toBeVisible();
    await expect(page.locator('[data-tour="music-library"]')).toBeVisible();
    await expect(spotlight).toHaveAttribute('data-step', '3');

    // Step 5: Scheduler (should auto-expand right panel)
    await tour.getByRole('button', { name: 'Next' }).click();
    await expect(tour.getByText(/Step 5 of 6/i)).toBeVisible();
    await expect(page.locator('[data-tour="scheduler"]')).toBeVisible();
    await expect(spotlight).toHaveAttribute('data-step', '4');

    // Step 6: Settings menu in header
    await tour.getByRole('button', { name: 'Next' }).click();
    await expect(tour.getByText(/Step 6 of 6/i)).toBeVisible();
    await expect(spotlight).toHaveAttribute('data-step', '5');
    await expect.poll(async () => {
      const box = await spotlight.boundingBox();
      return box?.y ?? 999;
    }, { timeout: 5_000 }).toBeLessThan(120);

    await tour.getByRole('button', { name: 'Finish' }).click();
    await expect(tour).toBeHidden();

    // 4. WebSocket connection remains active
    await expect(page.getByText('CONNECTED')).toBeVisible();
  });
});
