# Cómo Actualizar tu Informe PDF en Overleaf (5 Minutos)

Para que tu informe de 22 páginas quede **100% alineado con la pauta de la Presentación 3** (*coherencia desde el inicio + interfaz de transaccionalidad con evidencia en BD + dashboard de negocio que recoge la transacción almacenada*), sigue estos 3 pasos rápidos en tu proyecto de **Overleaf**:

1. **Sube las 3 capturas reales generadas en esta misma carpeta (`entregable_overleaf/`):**
   - `fig_interfaz_transaccional.png` (Formulario transaccional + Evidencia post-COMMIT en BD)
   - `fig_dashboard_negocio.png` (5 KPIs + Aviso en vivo + Tabla con fila `NUEVA EN BD`)
   - `fig_dashboard_graficos.png` (Gráficos ejecutivos de ingresos en SQL + Top contenidos en MongoDB)

2. **Actualiza 2 frases cortas de coherencia inicial:**
   - **En el Resumen (pág. i) y en la Tabla 1 (Sección 3, pág. 3):** cambia la descripción de *Presentación 3 (final)* para que mencione explícitamente la **interfaz de transaccionalidad con evidencia en base de datos** y el **dashboard ejecutivo del negocio en vivo** (tienes el texto exacto al inicio de `ajustes_presentacion3.tex`).
   - **En la Tabla 6 (Sección 8.1, pág. 11):** quita la palabra *"opcional"* en la fila de `app_streamlab.py, web/` para presentarla como el componente principal de cierre tecnológico.

3. **Pega las 2 subsecciones nuevas en la Sección 9 (pág. 12–14):**
   - Copia el bloque completo de `\subsection{Interfaz de transaccionalidad...}` y `\subsection{Dashboard ejecutivo del negocio...}` desde [ajustes_presentacion3.tex](./ajustes_presentacion3.tex) al final de la Sección 9 de tu archivo `.tex` y recompila el PDF.
