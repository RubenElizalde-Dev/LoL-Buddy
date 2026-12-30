# LoL Buddy (Made with AI)

> 🤖 Este proyecto fue hecho con inteligencia artificial (Claude, de Anthropic): el código y la interfaz. El icono del pingüino lo hizo Kodda.

<p align="center">
  <a href="comercial/lol-buddy-comercial.mp4"><img src="comercial/preview.gif" width="300" alt="Comercial de LoL Buddy"></a><br>
  <sub>▶️ <a href="comercial/lol-buddy-comercial.mp4">Ver el comercial con sonido (MP4)</a></sub>
</p>

Asistente para la selección de campeón de **League of Legends**. Lo dejas abierto, buscas partida y juegas: el programa se encarga del resto.

## Qué hace

- **Acepta la partida** en cuanto aparece.
- **Banea** al campeón más baneado del parche **de tu línea** (según op.gg), o el más baneado general si no hay línea. Nunca banea a tus mains ni a tus first picks (de ninguna línea), ni lo que haya seleccionado un aliado.
- **Elige campeón** según tu línea y tu rival de línea:
  - Si uno de tus **mains** (máx. 5 por línea) tiene buen win rate en esa partida, elige ese.
  - Si no, elige el **mejor campeón para la partida** (solo campeones que de verdad se juegan en esa línea).
  - En partidas sin líneas (blind) elige tu main o el mejor campeón del momento.
  - **First pick o rival desconocido**: primero tus campeones de la pestaña **First pick** (hasta 5 por línea que para ti son seguros). Si la línea está vacía, tu main o, si no tienes (o si así lo eliges en Ajustes), un **pick seguro** automático: buen win rate y sin counters fuertes.
- **Tú decides entre 3 opciones**: antes de banear y antes de elegir campeón, la ventana te muestra las 3 mejores opciones con su motivo. Haz clic en una; si no eliges en 10 segundos, tomo la mejor. Se puede apagar o cambiar el tiempo en **Ajustes**.
- **Runas**: la página con mejor win rate para tu campeón **contra tu rival**. Si op.gg falla, usa las recomendadas por Riot.
- **Objetos**: crea un set de objetos en la tienda del juego para tu campeón: inicio, núcleo con mejor win rate contra tu rival, botas según el daño enemigo y objetos **contra su equipo** (anticuración si tienen curación, resistencia mágica o armadura si tienen mucho AP o AD). Se ajusta mientras eligen los enemigos y no toca tus otros sets. Si abres LoL Buddy con la partida ya empezada, lee los equipos de la partida y lo pone igual.
- **Elige cómo jugar**: al seleccionar campeón ves 11 estilos (AP, letalidad, crítico, al impacto, híbrido, tanque, vida gigante, velocidad...). Pulsa uno antes de que empiece la partida y cambio tus runas y el set de objetos. Los que la gente juega muestran su win rate de op.gg; los demás salen como *experimentales* (sin datos).
- **Tus propias runas**: si cambias las runas en el cliente, pulsa **Guardar mis runas actuales** (tarjeta de Runas en *En vivo*) y las usaré siempre con ese campeón en vez de las de op.gg. Se olvidan desde la misma tarjeta o en **Ajustes**.
- **Resumen al terminar cada partida**: tu KDA, súbditos, daño y visión por minuto comparados con tus medias (con ese campeón o en esa línea) y con la media mundial de op.gg, más un consejo sobre tu peor número.
- **Estadísticas**: pestaña con tu rango y LP de Solo/Dúo y Flexible, cuánto LP ganas y pierdes de media, cuántas partidas te faltan para subir de división a tu ritmo, tus últimas partidas, tu win rate por campeón y por línea, tu racha y la tendencia. El LP se guarda en `progreso.json` (junto a `config.json`).
- **Ayuda en partida** (API oficial de Riot *Live Client Data*, solo información): te avisa cuando un enemigo compra un objeto clave (Zhonya, Ángel de la Guarda, Fajín de Mercurio, Velo...) o va muy fuerte, y te recomienda tu próximo objeto según cómo va la partida (anticuración, resistencias, penetración o el siguiente de tu set). LoL Buddy no juega por ti.
- **Jugar en dúo**: si juegas con un amigo en la sala, elijo pensando en su campeón (sinergia según op.gg) y, en partidas sin líneas, tomo un main de otra línea que la suya. Si los dos eligen la misma línea principal en la sala, te aviso.
- **Rivales difíciles para ti**: LoL Buddy lee contra quién jugaste en cada partida de tu historial (`rivales.json`). Al banear propone primero al rival de tu línea contra el que más pierdes, y al elegir lo tiene en cuenta y te avisa con consejos.
- **Repaso de la semana** (en *Estadísticas*): tu mejor y tu peor campeón, en qué línea subes más LP, a qué horas ganas más y tus rivales más difíciles.
- **Objetivo de LP**: marca una meta (por ejemplo, Esmeralda IV) y ve tu progreso y cuántas partidas te faltan a tu ritmo.
- **Temporizadores de jungla** (en partida, solo información): apunta cuándo cae el dragón, el barón o el heraldo y te avisa 1 minuto antes de que reaparezcan.
- **Plan de partida** en la pantalla de carga: cómo ganas con tu campeón contra el suyo, cuándo eres más fuerte y a qué enemigo vigilar.
- **Revisar a los jugadores**: en la selección de campeón, tus aliados; en la pantalla de carga, los 10. De cada uno ves su rango, cómo le va en sus últimas partidas (rachas, KDA, si juega mucho ese campeón o va fuera de su línea) y si **ya jugaste con o contra esa persona**: cuántas veces, si ganaron y si jugó bien o mal. Los enemigos no se revisan durante la selección (sus nombres están ocultos).
- **Modo ligero** (en *Ajustes*): para PCs justas. Apaga lo que más trabaja (revisar a los jugadores, rivales difíciles, dúo, sinergia, aviso de matchup, ayuda y temporizadores en partida, plan de partida y animaciones), cierra la ventana durante la partida y mira el cliente con menos frecuencia fuera de la selección. Aceptar, banear, elegir, runas, hechizos y objetos siguen igual, y tus ajustes vuelven a como estaban al quitarlo.
- **Perfiles**: guarda tus mains y ajustes con un nombre ("SoloQ en serio", "ARAM"...) y cambia entre ellos con un clic.
- **Notificación de Windows** cuando se encuentra partida.
- **Controlar desde el celular**: actívalo en Ajustes y escanea el QR. Te llega un aviso al celular (aunque esté bloqueado) cuando se encuentra partida, con tu línea, y eliges tu baneo y tu campeón entre las 3 opciones desde ahí, estés donde estés. Gratis y sin crear cuentas: usa un túnel de Cloudflare (la app descarga el conector oficial la primera vez) y notificaciones push estándar. Funciona en Android (Chrome) y en iPhone con iOS 16.4+ (agregándola a la pantalla de inicio). Solo tu celular, con la clave secreta del QR, puede ver la selección y elegir; nada más de la app se puede tocar desde fuera.
- **Sugerencias para ampliar tu lista**: en *Mains*, 3 campeones por línea que ganan mucho ahora y se parecen a tus mains; un clic y los añades.
- **Hechizos**: Flash en **D** o en **F**, como prefieras **en cada línea** (por defecto D), y el mejor segundo hechizo en la otra tecla (Castigo en jungla).
- **Orden de habilidades**: en *En vivo* te dice qué habilidad subir en cada nivel (1-18) y cuál maximizar primero.
- **Guía "Cómo disfrutar mejor la app"**: se abre la primera vez y te ayuda a poner tus mains, tus first picks y tus ajustes paso a paso. Puedes volver a abrirla desde el menú.
- **Se apaga al cerrar la ventana**: unos segundos después de cerrarla, LoL Buddy se cierra y deja de elegir por ti.
- **Interfaz** con tu campeón en vivo, baneo, hechizos, runas, equipos, editor de mains, ajustes y registro.
- **Si había una versión vieja abierta**, la nueva la cierra y toma su lugar (antes se abría la ventana de la vieja).
- **Actualizaciones con un clic**: al abrirse y cada 10 minutos revisa si hay una versión nueva en Releases. Si la hay, aparece el botón **Actualizar a vX** debajo de la versión (abajo a la izquierda); solo se instala si lo pulsas, y no se puede durante una partida ni en selección de campeón.
- **Simulación**: prueba todo sin entrar en cola y sin tocar tu cliente, como una partida real: baneos de los dos equipos, orden de picks 1-2-2-2-2-1 (a veces empieza el enemigo) y la fase en la que va en todo momento.

## Cómo usarlo

**Solo necesitas el `.exe`** (no hace falta instalar Python ni nada más).

1. Descarga `LoL.Buddy.exe` desde la sección **Releases** de este repositorio.
2. Ponlo en una carpeta (ahí se crearán `config.json` con tus mains y `registro.txt`).
3. Haz doble clic. Al arrancar comprueba lo que necesita:
   - **Microsoft Edge** (para la ventana; viene con Windows). Si falta, te pregunta y lo instala.
   - **League of Legends**. Si no está instalado, te pregunta tu servidor (LAN, LAS, NA, EUW...) y lo instala con el instalador oficial de Riot.
4. Abre el cliente de League e inicia sesión: LoL Buddy se conecta solo.

La primera vez Windows puede mostrar *"Windows protegió su PC"* (el .exe no está firmado): **Más información → Ejecutar de todas formas**.

## Configuración

Todo se cambia desde la pestaña **Ajustes** y **Mains** de la interfaz, o editando `config.json`:

| Opción | Qué hace |
|---|---|
| `mains` | Hasta 5 campeones por línea (`TOP`, `JUNGLE`, `MID`, `ADC`, `SUPPORT`) en orden de preferencia |
| `main_winrate_minimo` | Win rate mínimo para usar un main (por defecto 49%) |
| `rol_principal_minimo` | Evita picks raros: el campeón debe jugarse en esa línea al menos este % |
| `flash_tecla` | Tecla de Flash por línea: `"D"` o `"F"` (ej. `{"TOP": "F", "MID": "D", ...}`) |
| `first_pick` | Hasta 5 campeones seguros por línea para cuando aún no se sabe tu rival |
| `primer_pick` | Si aún no se sabe tu rival: `"main"` (tu main; si no tienes, pick seguro) o `"safe"` (siempre pick seguro) |
| `rango_estadisticas` | Rango de las estadísticas de op.gg (`emerald_plus`, `diamond_plus`, ...) |
| `dar_opciones` | `true` = te muestra 3 opciones antes de banear y de elegir |
| `opciones_segundos` | Segundos para elegir una de las 3 opciones antes de tomar la mejor (por defecto 10) |
| `avisar_al_elegir` | `true` = cuando te toca elegir, la ventana se trae al frente (una vez) y suena un aviso |
| `skin_aleatoria` | `true` = al bloquear tu campeón, pone una de tus skins de ese campeón al azar (y uno de sus cromas, si tienes) |
| `historial_propio` | `true` = lee tus últimas 100 partidas: si ganas mucho (o poco) con un campeón, lo tiene en cuenta (como mucho ±4 puntos) |
| `composicion_equipo` | `true` = si a tu equipo le falta daño mágico, físico o un tanque, prefiere campeones que lo den |
| `sinergia` | `true` = ADC y support: prefiere campeones que ganan más con el campeón de tu compañero de línea |
| `aviso_matchup` / `matchup_dificil` | avisa con consejos si tu campeón gana menos de `matchup_dificil` (47 %) contra tu rival |
| `aram_auto` / `aram_reroll` | ARAM: toma del banco un campeón mejor que el tuyo; si no hay y el tuyo gana poco, usa una tirada |
| `aviso_descanso` | `true` = tras 3 derrotas seguidas sugiere un descanso |
| `resumen_partida` | `true` = al terminar cada partida, muestra tu resumen con un consejo |
| `ayuda_partida` | `true` = en partida, avisos de objetos clave del enemigo y próximo objeto recomendado (solo información) |
| `notificaciones` | `true` = notificación del sistema cuando se encuentra partida |
| `movil` | `true` = controlar desde el celular (avisos y elegir las 3 opciones) |
| `movil_segundos` | Con un celular vinculado, segundos que espero a que elijas (10-28; el cliente da unos 30 por turno) |
| `duo` | `true` = si juegas con un amigo, elegir pensando en su campeón y avisar si eligen la misma línea |
| `rivales_dificiles` | `true` = usar tu historial para banear y elegir contra los rivales con los que más pierdes |
| `temporizadores` | `true` = en partida, avisar 1 minuto antes de que reaparezcan el dragón y el barón |
| `plan_partida` | `true` = 3 claves para la partida en la pantalla de carga |
| `info_jugadores` | `true` = revisar a los jugadores de tu partida (rango, racha y si ya jugaste con o contra ellos) |
| `cerrar_en_partida` | `true` = al empezar la partida se cierra la ventana (más memoria para el juego) y se vuelve a abrir al terminar |
| `modo_ligero` | `true` = modo ligero: apaga las funciones que más gastan (tus ajustes se conservan para cuando lo quites) |
| `meta_lp` | Tu objetivo de LP (se pone desde *Estadísticas*) |
| `perfiles` / `perfil` | Tus perfiles guardados y el activo (se manejan desde *Ajustes*) |
| `runas_propias` | Tus runas guardadas por campeón (se guardan desde *En vivo*; tienen prioridad sobre op.gg) |
| `idioma` | `"es"` (español) o `"en"` (inglés) |
| `lock_in` | `false` = solo selecciona el campeón, no lo bloquea |
| `ban_delay_seconds`, `ban_retry_seconds`, `pick_delay_seconds` | Tiempos de espera |

Todas las esperas se ajustan al reloj del cliente: aunque pongas los tiempos al máximo, LoL Buddy acepta, banea y elige al menos 3 segundos antes de que se acabe tu turno.

## Desde el código

Requiere Python 3 (sin librerías extra).

```
python app.py              # interfaz
python lol_auto.py         # versión solo consola
python lol_auto.py --test  # comprueba conexión y datos
python simular.py mid      # simulación en consola
compilar.bat               # genera LoL Buddy.exe (necesita: pip install pyinstaller)
```

## Archivos

| Archivo | Qué es |
|---|---|
| `app.py` | Ventana / servidor local de la interfaz |
| `ui.html` | La interfaz |
| `lol_auto.py` | El bot: conexión con el cliente (LCU), op.gg, baneo, pick, runas, hechizos |
| `extras.py` | Resumen de partida, estadísticas y LP, ayuda en partida, notificaciones y sugerencias |
| `remote.py` | Control desde el celular: túnel de Cloudflare, servidor que solo da la selección y avisos al celular |
| `webpush.py` | Notificaciones push (VAPID y cifrado) con la librería estándar de Python |
| `qr.py` | Dibuja el QR para vincular el celular |
| `docs/movil/` | La página del celular (GitHub Pages): se instala como app y recibe los avisos |
| `simular.py` | Selección de campeón simulada para probar |
| `updater.py` | Busca versiones nuevas en GitHub Releases y las instala al pulsar Actualizar |
| `preflight.py` | Comprobaciones al arrancar (navegador, League) e instalación con winget en Windows |
| `compilar.bat` | Compila `LoL Buddy.exe` |
| `config.json` | Tus mains y ajustes |
| `progreso.json` | Tu LP tras cada clasificatoria (se crea solo; no se sube a GitHub) |
| `rivales.json` | Tu rival de línea y los demás jugadores de cada partida de tu historial (se crea solo; no se sube a GitHub) |
| `movil.json` | Clave secreta y celulares vinculados (se crea solo; no se sube a GitHub). `cloudflared` se descarga junto a él |
| `icono.ico` | Icono |

## Aviso

Usa la API local del cliente de League (como Blitz o Porofessor) y no toca nada dentro de la partida. Aun así, Riot no aprueba oficialmente la selección automática de campeones: úsalo bajo tu responsabilidad. LoL Buddy no está afiliado ni respaldado por Riot Games ni por op.gg.
