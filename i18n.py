"""Traduccion al ingles de los mensajes del programa (registro, motivos, objetos...).

Los mensajes se escriben en espanol en el codigo; si el idioma elegido es ingles, tr() los
traduce por frases justo antes de mostrarlos. Asi un mensaje que lleva dentro otro (por ejemplo,
el motivo de un pick dentro de una linea del registro) se traduce entero.
Lo que no este aqui se queda en espanol (mejor eso que un texto roto).
"""
import re

LANG = {"code": "es"}   # lo comparte lol_auto (LANG del programa)

N = r"(.+?)"            # un nombre (campeon, objeto, runa...)
P = r"([\d.,]+%)"       # un porcentaje

# (patron en espanol, texto en ingles). Se aplican en orden: los mas largos primero.
_PHRASES = [
    # ---- motivos de la eleccion de campeon
    (rf"tus mains no rinden bien contra {N}, así que es la mejor opción contra {N}: gana el {P} de las veces",
     r"your mains don't do well against \1, so it's the best option against \2: wins \3 of the time"),
    (rf"tus mains no rinden bien, así que es la mejor opción: gana el {P} de las veces",
     r"your mains don't do well, so it's the best option: wins \1 of the time"),
    (rf"es la mejor opción contra {N}: gana el {P} de las veces", r"it's the best option against \1: wins \2 of the time"),
    (rf"es la mejor opción: gana el {P} de las veces", r"it's the best option: wins \1 of the time"),
    (rf"también es buena opción contra {N}: gana el {P} de las veces", r"also a good option against \1: wins \2 of the time"),
    (rf"también es buena opción: gana el {P} de las veces", r"also a good option: wins \1 of the time"),
    (rf"es tu main y gana el {P} de las veces contra {N}(?=,|$|\.|;)", r"it's your main and wins \1 of the time against \2"),
    (rf"es tu main y gana el {P} de las veces", r"it's your main and wins \1 of the time"),
    (r"es tu main \(partida sin líneas\)", "it's your main (no-lanes game)"),
    (rf"es el mejor campeón del momento: gana el {P} de sus partidas \(partida sin líneas\)",
     r"it's the best champion right now: wins \1 of its games (no-lanes game)"),
    (r"sin linea y sin datos", "no lane and no data"),
    (r"es uno de tus first picks \(todavía no se sabe quién es tu rival\)", "it's one of your first picks (your opponent isn't known yet)"),
    (r"es tu main \(todavía no se sabe quién es tu rival\)", "it's your main (your opponent isn't known yet)"),
    (r"es tu main \(no hay datos de internet\)", "it's your main (no online data)"),
    (rf"es un pick seguro \(todavía no se sabe quién es tu rival\): gana el {P} de sus partidas y ni contra su peor rival baja de {P}",
     r"it's a safe pick (your opponent isn't known yet): wins \1 of its games and never drops below \2 even against its worst matchup"),
    (r"no encontré candidatos", "no candidates found"),
    (r"lo elegiste tú de las opciones", "you chose it from the options"),
    (r"lo elegiste tú", "you chose it"),
    (r"es tu main", "it's your main"),
    (r"no hay datos", "no data"),
    (r"ya estabas en partida", "you were already in game"),
    (rf"tu rival de línea es {N}: {N} le gana el {P} de las veces", r"your lane opponent is \1: \2 beats them \3 of the time"),
    (rf"tu rival de línea es {N} \(no hay suficientes datos de este enfrentamiento\)",
     r"your lane opponent is \1 (not enough data for this matchup)"),
    (r", y ", ", and "),

    # ---- seleccion de campeon (registro)
    (r"Ya casi se acaba el turno: tomo la mejor opción, ", "Your turn is almost over: taking the best option, "),
    (r"^Baneo: elige una de estas opciones en la ventana", "Ban: pick one of these options in the window"),
    (r"^Campeón: elige una de estas opciones en la ventana", "Champion: pick one of these options in the window"),
    (r"Si no eliges en (\d+) s", r"If you don't choose within \1 s"),
    (r" \(el cliente solo deja (\d+) s\)", r" (the client only allows \1 s)"),
    (rf", tomo {N}\.$", r", I'll take \1."),
    (r"No elegiste a tiempo: tomo la mejor opción, ", "You didn't choose in time: taking the best option, "),
    (rf"^Elegiste a {N}\.$", r"You chose \1."),
    (rf"^Elegiste a {N} desde el celular\.$", r"You chose \1 from your phone."),
    (r"Partida encontrada: la acepté por ti\.", "Match found: I accepted it for you."),
    (r"Selección terminada\. Listo para la siguiente partida\.", "Champ select is over. Ready for the next game."),
    (r"No pude leer la partida en curso: ", "Couldn't read the current game: "),
    (rf"Ya estás en partida: juegas {N} contra ", r"You're already in game: playing \1 against "),
    (r"equipo desconocido", "unknown team"),
    (r"Empezó la selección de campeón\. Tu línea: ", "Champ select started. Your lane: "),
    (r"sin línea \(blind\)", "no lane (blind)"),
    (rf"Cambiaste de línea: ahora juegas {N}\. Recalculo tu campeón y tu baneo\.",
     r"You swapped lanes: you now play \1. Recalculating your champion and ban."),
    (rf"Cambiaste el orden de selección: ahora eres el pick (\d+) de tu equipo\. Recalculo tu campeón\.",
     r"Your pick order changed: you're now your team's pick \1. Recalculating your champion."),
    (r"Cambiaste el orden de selección: ahora eres otro turno\. Recalculo tu campeón\.",
     "Your pick order changed. Recalculating your champion."),
    (r"No pude banear después de varios intentos\. Hazlo tú a mano\.", "Couldn't ban after several tries. Do it manually."),
    (r"No pude elegir campeon después de varios intentos\. Hazlo tú a mano\.", "Couldn't pick after several tries. Do it manually."),
    (r"Vuelvo a intentar banear \(intento (\d+)\)\.\.\.", r"Trying to ban again (attempt \1)..."),
    (r"Vuelvo a intentar elegir campeon \(intento (\d+)\)\.\.\.", r"Trying to pick again (attempt \1)..."),
    (r"No pude leer los mas baneados de internet", "Couldn't load the most banned champions"),
    (r"No pude leer los campeones de tu linea \((.*)\); baneo el mas baneado general\.",
     r"Couldn't load your lane's champions (\1); banning the most banned overall."),
    (r"No encontré a quién banear; banea tú a mano\.", "Couldn't find anyone to ban; ban manually."),
    (rf"Baneé a {N}: ", r"Banned \1: "),
    (r"es el rival contra el que más pierdes tú", "it's the opponent you lose to most"),
    (r"tú solo le ganaste (\d+) de (\d+) partidas", r"you only beat them \1 of \2 games"),
    (r"No pude preparar el plan de partida: ", "Couldn't prepare the game plan: "),
    (r"Empezó la partida: cierro la ventana de LoL Buddy para que el juego tenga más memoria\. Sigo funcionando y la vuelvo a abrir al terminar\.",
     "The game started: I'm closing the LoL Buddy window so the game gets more memory. I keep working and will reopen it when the game ends."),
    (r"La partida terminó: vuelvo a abrir la ventana de LoL Buddy\.", "The game ended: reopening the LoL Buddy window."),
    (r"No pude revisar a un jugador: ", "Couldn't check a player: "),
    (r"es el más baneado de tu línea", "most banned in your lane"),
    (r"es el más baneado que quedaba libre", "most banned still available"),
    (rf"\(lo banean en el {P} de las partidas\)", r"(banned in \1 of games)"),
    (rf"lo banean en el {P} de las partidas", r"banned in \1 of games"),
    (rf"El cliente aún no deja banear a {N}; lo intento de nuevo en (\d+) s\.",
     r"The client doesn't allow banning \1 yet; retrying in \2 s."),
    (r"\(no pude guardar diagnostico: ", "(couldn't save diagnostics: "),
    (rf"No elijo a {N} contra {N} porque lo marcaste para evitar\.", r"Not picking \1 against \2 because you marked it to avoid."),
    (rf"No elijo a {N} porque lo marcaste para evitar\.", r"Not picking \1 because you marked it to avoid."),
    (r"No pude leer las estadísticas de internet \((.*)\); uso tus mains\.", r"Couldn't load online stats (\1); using your mains."),
    (rf"No pude decidir campeón \({N}\)\. Elige tú a mano\.", r"Couldn't decide a champion (\1). Pick manually."),
    (rf"Pre-seleccioné a {N}: ", r"Hovered \1: "),
    (rf"Elegí y bloqueé a {N}: ", r"Picked and locked \1: "),
    (rf"Seleccioné a {N} sin bloquearlo: ", r"Selected \1 without locking: "),
    (r"El cliente rechazó la orden: ", "The client rejected the request: "),
    (r"\(aviso\) no reconozco el main '(.+?)' en config\.json", r"(warning) I don't recognize the main '\1' in config.json"),
    (r"(\d+) campeones cargados\.", r"\1 champions loaded."),

    # ---- skins
    (r"No pude leer tus skins", "Couldn't read your skins"),
    (rf"No tienes skins de {N}: se queda la normal\.", r"You have no skins for \1: keeping the default."),
    (rf"Skin al azar: {N} con el croma {N} \(de (\d+) que tienes\)\. Tienes (\d+) skins de {N}\.",
     r"Random skin: \1 with the \2 chroma (of \3 you own). You own \4 skins for \5."),
    (rf"Skin al azar: {N}\. Tienes (\d+) skins de {N}\.", r"Random skin: \1. You own \2 skins for \3."),

    # ---- runas, hechizos, habilidades
    (r"No pude leer las runas de internet \((.*)\); uso las recomendadas por Riot\.",
     r"Couldn't load runes online (\1); using Riot's recommended ones."),
    (r"No pude leer el orden de habilidades: ", "Couldn't read the skill order: "),
    (r"No pude poner hechizos: ", "Couldn't set summoner spells: "),
    (r"No pude poner runas: ", "Couldn't set runes: "),
    (r"No encontré runas para este campeón\.", "Couldn't find runes for this champion."),
    (rf"Puse las runas de {N}: ", r"Set the runes for \1: "),
    (rf"las que más ganan contra {N}: {P}", r"highest win rate against \1: \2"),
    (rf"las que más ganan: {P}", r"highest win rate: \1"),
    (r"recomendadas por Riot", "recommended by Riot"),
    (rf"Hechizos: {N} en la D y {N} en la F\.", r"Spells: \1 on D and \2 on F."),

    # ---- objetos
    (r"No pude poner el set de objetos \((.*)\); lo intento de nuevo en 10 s\.", r"Couldn't set the item set (\1); retrying in 10 s."),
    (r"No pude poner el set de objetos: ", "Couldn't set the item set: "),
    (r"No encontré objetos para este campeón\.", "Couldn't find items for this champion."),
    (r"Set de objetos listo en la tienda: ", "Item set ready in the shop: "),
    (r"Ajusté el set contra su equipo: ", "Adjusted the set against their team: "),
    (r"Contra su equipo: ", "Against their team: "),
    (r"anticuración porque se curan mucho: ", "anti-heal because they heal a lot: "),
    (r"resistencia mágica porque tienen mucho daño mágico", "magic resist because they deal a lot of magic damage"),
    (r"armadura porque tienen mucho daño físico", "armor because they deal a lot of physical damage"),
    (r"anticuración", "anti-heal"),
    (r"resistencia mágica", "magic resist"),
    (r"armadura", "armor"),
    (r"^Inicio$", "Starting"),
    (r"^Nucleo", "Core"),
    (r"^Otros buenos$", "Other good items"),
    (r"^Enemigos: ", "Enemies: "),
    (r" · curan: ", " · healers: "),

    # ---- lineas
    (r"\bJungla\b", "Jungle"),

    # ---- programa (app.py)
    (r"Conectado al cliente como ", "Connected to the client as "),
    (r"No pude leer las lineas de los campeones \(lo intento de nuevo en 30 s\): ",
     "Couldn't load champion lanes (retrying in 30 s): "),
    (r"Se perdio la conexion con el cliente\. Esperando a que vuelva\.\.\.", "Lost the connection to the client. Waiting for it..."),
    (r"Ajustes restablecidos a los de fábrica \(tus mains y first picks no se tocaron\)\.",
     "Settings reset to factory defaults (your mains and first picks were kept)."),
    (r"Bot ACTIVADO\.", "Bot ON."),
    (r"Bot en PAUSA \(no hara nada en el cliente\)\.", "Bot PAUSED (it won't do anything in the client)."),
    (rf"--- Simulación de {N} iniciada \(no toca tu cliente\)\. ---", r"--- \1 simulation started (your client isn't touched). ---"),
    (r"--- Simulación terminada\. ---", "--- Simulation finished. ---"),
    (r"Error en la simulacion: ", "Simulation error: "),
    (r"Se abrió otra versión de LoL Buddy; esta se cierra\.", "Another LoL Buddy version opened; closing this one."),
    (r"Ventana cerrada\. Adios\.", "Window closed. Bye."),
    (rf"Actualizando a {N}\. Descargando\.\.\.", r"Updating to \1. Downloading..."),
    (r"No pude actualizar: ", "Couldn't update: "),
    (rf"Actualizado a {N}\. Reiniciando\.\.\.", r"Updated to \1. Restarting..."),
    (rf"Hay una version nueva: {N}\. Pulsa Actualizar cuando quieras\.", r"A new version is out: \1. Press Update whenever you want."),
    (rf"Estaba abierta otra versión de LoL Buddy \({N}\); la cierro para abrir la v(\S+)\.",
     r"Another LoL Buddy version was open (\1); closing it to open v\2."),
    (r"desconocida", "unknown"),
    (rf"LoL Buddy v(\S+) iniciado\.", r"LoL Buddy v\1 started."),
    (r"\(actualizado desde v(\S+)\)", r"(updated from v\1)"),

    # ---- simulacion (estado en la interfaz)
    (r"^Partida encontrada$", "Match found"),
    (r"Aceptando la partida por ti\.\.\.", "Accepting the match for you..."),
    (r"^Planificación$", "Planning"),
    (r"Le enseño a tu equipo el campeón que pienso elegir\.", "Showing your team the champion I plan to pick."),
    (r"Tu baneo ya está puesto\. Esperando a los demás\.\.\.", "Your ban is in. Waiting for the others..."),
    (r"Elige a quién banear en las 3 opciones; si no eliges, baneo al más peligroso de tu línea\.",
     "Choose who to ban from the 3 options; if you don't, I ban the most dangerous one in your lane."),
    (r"^Seleccionando baneos$", "Banning"),
    (r"^¡Es tu turno!$", "It's your turn!"),
    (r"Turno (\d+) de (\d+)", r"Turn \1 of \2"),
    (r"elige una de las 3 opciones; si no eliges, bloqueo la mejor\.", "pick one of the 3 options; if you don't, I lock the best."),
    (r"elige el equipo enemigo", "the enemy team picks"),
    (r"eligen el equipo enemigo", "the enemy team picks"),
    (r"elige tus aliados", "your allies pick"),
    (r"eligen tus aliados", "your allies pick"),
    (r" Tu campeón ya está bloqueado\.", " Your champion is already locked."),
    (r"^Selección de campeón$", "Champion select"),
    (r"^Preparándose para la partida$", "Getting ready for the game"),
    (r"Runas, hechizos y objetos listos\.", "Runes, spells and items ready."),
    (r"^Simulación terminada$", "Simulation finished"),
    (r"Así funcionaría en una partida de verdad\.", "That's how it would work in a real game."),
    (r"^Preparando la simulación$", "Preparing the simulation"),
    (r"Buscando una partida de prueba\.\.\.", "Finding a test match..."),
    # ---- tus runas, resumen de partida
    (rf"Guardé tus runas para {N}: las usaré siempre con este campeón\.", r"Saved your runes for \1: I'll always use them with this champion."),
    (rf"Olvidé tus runas de {N}: vuelvo a usar las que más ganan\.", r"Forgot your runes for \1: back to the highest win rate ones."),
    (r"tus runas guardadas", "your saved runes"),
    (r"No pude hacer el resumen de la partida: ", "Couldn't build the game summary: "),
]
_COMPILED = [(re.compile(p), r) for p, r in _PHRASES]


def tr(text):
    """El texto en ingles si ese es el idioma elegido (si no, tal cual)."""
    if LANG["code"] != "en" or not isinstance(text, str) or not text:
        return text
    for rx, rep in _COMPILED:
        text = rx.sub(rep, text)
    return text
