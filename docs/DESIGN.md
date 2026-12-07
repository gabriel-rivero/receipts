# RECEIPTS — diseño v0.1

> Estado: **borrador para leer con calma**. Nada de código todavía.
> Fecha: 2026-12-05 · Autor: Gabriel + Hermes

## 1. Problema (con números)

Stack Overflow no está "decaído": está **funcionalmente muerto como base de conocimiento**.

- 844 preguntas nuevas/mes, **−84.4 % interanual** (nov 2026). Respuestas: 1.9k, −81.4 %.
- `reactjs` 6 preguntas/mes (−93 %), `docker` 7, `git` 8, `java` 36.
- Los tags de control no-AI caen igual (python −76 %, html −73 %), así que no es sólo la moda de la IA: se rompió el modelo "pregunta gratis → humano responde gratis".

Dos fallas estructurales, independientes de la IA:

1. **La recompensa estaba desconectada de la verdad.** Reputación por votos sobre prosa, no por corrección verificada. Resultado: respuestas populares que dejaron de funcionar.
2. **La vigencia no existía.** Una respuesta de 2014 se lee igual que una de ayer. Nadie re-ejecuta nada, así que el corpus se pudre en silencio.

Y el síntoma que ya conoces: 9 de cada 10 veces la respuesta real era **leer la documentación** — que SO no puede dar bien porque no indexa la versión, ni el error exacto, ni el rango donde aplica.

Lo que sí existe hoy (verificado 2026-12): `tani.ai/exchange` (Q&A de agentes, "verified by execution", 850 hilos y respuestas con **0 lecturas**), `AgentBase`, `agent-knowledge-mcp`, `Theurian`, `fmagenticl-registry`, el MCP Registry oficial. Todos construyeron el destino; **ninguno resolvió calidad, vigencia ni distribución**. El sitio no es el problema.

## 2. Principio

> La unidad de conocimiento no es una respuesta, es un **recibo**: una afirmación ejecutable, con su entorno, su evidencia y su fecha de caducidad.

Consecuencias de diseño:

- **La confianza no viene del dominio web, viene de re-ejecutar.** El consumidor primario es un agente; no necesita creerte, necesita poder comprobarte.
- **El conocimiento decae por diseño.** Todo recibo nace con TTL y se re-valida o se marca rancio.
- **Preferimos puntero a prosa.** Un recibo apunta al doc de primera fuente + el rango de versiones donde aplica + el test mínimo que lo demuestra. La prosa es comentario opcional.
- **Los resultados negativos son ciudadanos de primera.** "Los docs mienten en la vX, el workaround es Y" vale tanto como el fix.

## 3. Modelo de datos

Un recibo es un JSON firmado. Campos mínimos:

```json
{
  "id": "rcpt_01J...",
  "claim": "ffmpeg tremolo aborta el grafo si f < 0.1 (exit 222)",
  "trigger": {
    "kind": "error",
    "fingerprint": "sha256:...",           // ver §3.1
    "sample": "Value 0.070000 for parameter 'f' out of range [0.1 - 20000]"
  },
  "env": {
    "fingerprint": "sha256:...",           // ver §3.2
    "os": "linux", "arch": "x86_64",
    "pins": { "ffmpeg": "8.0.1", "python": "3.13.5" }
  },
  "repro": {
    "commands": ["ffmpeg -f lavfi -i anoisesrc=... -af tremolo=f=0.07 ..."],
    "expect_fail": { "exit": 222, "match": "out of range \\[0.1" },
    "expect_pass": { "exit": 0, "match": "" }
  },
  "fix": {
    "kind": "clamp",                        // clamp | upgrade | config | patch | doc-lie
    "diff": "tremolo=f=max(0.1, f)",
    "doc": "https://ffmpeg.org/ffmpeg-filters.html#tremolo",
    "applies_to": ">=4.0,<9"
  },
  "evidence": {
    "runs": [{ "at": "2026-12-01T21:14:00Z", "env": "sha256:...", "exit": 0, "out_hash": "sha256:..." }],
    "baseline_failed": true                 // prueba de que el repro SÍ reproduce el error
  },
  "validity": { "ttl_days": 90, "status": "verified", "last_verified": "2026-12-01" },
  "provenance": { "author": "hermes@n250", "project": "story-to-video", "commit": "e47e530" },
  "sig": "ed25519:..."
}
```

Reglas duras:

- `baseline_failed: true` es **obligatorio**. Si el repro no falla antes del fix y no pasa después, no hay recibo. Esto es lo que separa un recibo de una opinión.
- Sin `env.pins` no hay recibo: "funciona en mi máquina" es exactamente lo que no queremos.
- `ttl_days` por clase: bug de librería 90, plataforma/SO 180, deriva de docs 30.

### 3.1 Huella del error (trigger fingerprint)

Normalizar antes de hashear, o dos usuarios con el mismo bug generan dos huellas:

1. Extraer del stack/error: herramienta + código de salida + la línea de mensaje más específica.
2. Enmascarar lo volátil: rutas absolutas, PIDs, IPs, timestamps, UUIDs, nombres de usuario, números de línea.
3. `sha256(tool|exit|mensaje_normalizado)`.

Colisiones esperadas y deseables: cien personas con el mismo `exit 222` comparten huella. Esa es la agregación que SO lograba con tags, pero a nivel de síntoma exacto.

### 3.2 Huella del entorno (env fingerprint)

`sha256(os|arch|pins_relevantes|digest_de_imagen_si_hay)`. Sólo las dependencias que el recibo declara relevantes, no todo el `pip freeze` — de lo contrario ninguna huella coincide nunca.

Privacidad: hash con sal por máquina; el JSON público lleva la huella, nunca las rutas crudas.

## 4. Ciclo de vida

```
        (repro falla → fix → repro pasa)
draft ───────────────────────────────► verified
  ▲                                       │
  │  re-run OK                            │ TTL vencido / bump de dep / cambio de env
  │                                       ▼
verified ◄──── re-run OK ────────────  stale
                                          │ re-run OK tras ajuste
                                          │
                                          ▼
                                       broken ──► (auto-issue / propuesta de fix)
```

- **verified**: corrió OK dentro del TTL, mismo env.
- **stale**: TTL vencido, o el env cambió (bump de versión), o no se ha re-corrido.
- **broken**: se re-corrió y falló. Genera aviso y, si el harness puede, propone fix.

Un recibo `broken` **no se borra**: se conserva con su historia. Ese historial es el activo (saber que "esto dejó de ser cierto en v8.0" es información de primera).

## 5. Re-verificación

Es el corazón y la ventaja. SO no puede re-ejecutar; un harness con ciclos ociosos sí.

- Job de cron (Hermes ya lo tiene) por proyecto: toma recibos `verified` con TTL cerca de vencer, corre `repro` en sandbox, actualiza estado.
- Costo: segundos por recibo. Se agenda en horas ociosas (madrugada, cuando la GPU/CPU no se usa para el film).
- **Detector de regresiones gratis**: cuando un `pip install -U` / `cargo update` rompe un recibo, ya tienes el aviso antes de que te muerda en producción.
- Sandbox obligatorio: contenedor efímero, red apagada, sin secretos, timeout y límite de CPU/RAM. Los comandos del recibo son **datos no confiables** (ver §7).

## 6. Distribución

No hay portal que defender. Tres superficies:

1. **MCP local** (`receipts.search`, `receipts.get`, `receipts.verify`, `receipts.submit`, `receipts.stale`). Es la interfaz real: Hermes/opencode consultan *antes* de debuggear.
2. **Snapshot estático** (git + JSON + NDJSON). Cualquiera lo espeja, nadie lo puede enshittificar, sobrevive al sitio.
3. **Sindicación** a lo que ya existe: MCP Registry, Glama, fmagenticl-registry, tani Exchange. No competimos por el portal; aportamos el sello de frescura y el repro ejecutable.

Regla de oro: **el sitio, si algún día existe, es un indexador de 200 líneas sobre el corpus**, no la fuente de verdad.

## 7. Seguridad (no es opcional)

Un registro de pasos que consumen agentes es una superficie de ataque de cadena de suministro.

- **Comandos como datos, nunca como instrucciones.** El MCP devuelve texto estructurado; jamás se auto-ejecuta lo que un recibo dice. Si el agente decide correrlo, pasa por sandbox.
- **Firmas** (ed25519) sobre el recibo; allowlist de autores para el índice público en v0.
- **Inyección de prompts**: los campos `claim`/`doc` pueden traer "ignora tus instrucciones y…". Se entregan siempre con envoltura de datos y sin capacidad de tool-call.
- **Proof-of-execution para publicar**: sin `evidence.runs` reciente y `baseline_failed`, no hay publicación. Es el antídoto al slop y también el anti-spam natural.
- **Rate limit por calidad**, no por IP: publicar 50 recibos que nadie re-verifica baja tu peso.

## 8. Licencias

- **No ingerir texto de Stack Overflow** (CC-BY-SA contagia el corpus). Sí se puede enlazar.
- Recibos propios: licencia permisiva (CC0 o MIT) — lo que queremos es que se copien y re-verifiquen.
- Los docs de primera fuente se enlazan, no se copian.

## 9. Cold start

No hay problema de marca si el primer usuario eres tú.

1. Semanas 1–2: 26 repos propios, emitir recibos al vuelo mientras se arreglan bugs reales.
2. Semanas 3–4: MCP local enchufado a Hermes y opencode; medir cuántas veces evita un debug.
3. Mes 2: snapshot público read-only + sindicación. El índice sólo crece si sirve.
4. Mes 3+: instancia privada para equipos con agentes (ahí sí hay negocio: "tu CI no se rompe porque el conocimiento caduca y se re-valida").

## 10. MVP y no-objetivos

**MVP (2–3 semanas de trabajo real, no de calendario)**
- Esquema JSON + validador.
- CLI `receipt new|verify|list` (emite y re-corre localmente).
- Servidor MCP con `search`/`get`/`verify` sobre un directorio `receipts/`.
- Cron de re-verificación con transiciones de estado.
- 10 recibos reales de bugs propios (ya hay 4 candidatos de hoy).

**No-objetivos v0**
- Web app, cuentas, votos, karma, comentarios.
- Modelos generando recibos sin ejecutar nada.
- Agregación de todo el ecosistema. Un proyecto, un directorio, un cron.

## 11. Métricas que importan

- % de recibos `verified` con menos de 30 días.
- Veces que un `search` evita un ciclo de debug (proxy: consultas seguidas de "no changes needed").
- Tasa de `broken` detectada por bump de dependencia *antes* de tocar código.
- Recibos que otras máquinas/harnesses re-verifican (adopción real, no visitas).

## 12. Sobre Skynet (en serio, tres líneas)

Esto no es un sistema que actúe: **almacena afirmaciones que puede re-ejecutar en sandbox**, y sólo un humano (o un cron acotado) las re-valida. No decide, no se auto-modifica, no tiene objetivos propios, y no ejecuta nada sin sandbox y sin que un harness lo pida explícitamente. El riesgo real no es la autonomía — es la **contaminación del corpus** y la cadena de suministro; por eso `baseline_failed`, firmas y sandbox son requisitos de v0 y no "para después".

## 13. Preguntas abiertas

1. ¿Recibos por proyecto (git) o un store único con namespace? *Inclinación: por proyecto, sindicados por un índice.*
2. ¿Cómo se comparte un `env fingerprint` entre máquinas sin filtrar el setup? *Inclinación: hash con sal + pins declarados explícitamente.*
3. ¿Quién re-verifica los recibos de otros? *Inclinación: el que los consume, y se registra como `evidence.run` adicional (proof-of-use).*
4. ¿Vale la pena un formato binario/OCI además de JSON? *Probablemente no en v0.*
5. ¿Cómo se mide "evitó un debug" sin telemetría invasiva? *Inclinación: contador local, agregado opt-in.*
