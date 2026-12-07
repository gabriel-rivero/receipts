# receipts

Conocimiento de programación como **recibos ejecutables** en vez de respuestas votadas.

Un recibo es una afirmación mínima con su entorno, su repro que falla antes y pasa
después, su evidencia, y su fecha de caducidad. La confianza no viene de un sitio
web: viene de poder re-ejecutarlo.

- Diseño: [`docs/DESIGN.md`](docs/DESIGN.md)
- Estado: borrador v0.1, sin código todavía.

## Por qué

Stack Overflow perdió 84 % de preguntas interanuales y su modelo de recompensa
(votos sobre prosa) nunca estuvo conectado con la verdad ni con la vigencia. Lo que
falta no es otro portal: es un artefacto que caduque, se re-valide y que un agente
pueda comprobar sin confiar en nadie.

## Forma del MVP

1. esquema + validador del recibo,
2. CLI `receipt new|verify|list`,
3. servidor MCP `search|get|verify` sobre `receipts/`,
4. cron de re-verificación con estados `verified → stale → broken`,
5. diez recibos reales de bugs propios.

Sin web, sin cuentas, sin karma.
