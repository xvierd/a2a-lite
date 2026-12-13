# Ejemplos de A2A Lite 1.4.0

**Los 46 scripts numerados de los paquetes se ejecutaron.** Se verificaron 37 recorridos completos y 9 parciales. En siete ejemplos se usaron los SDK reales con respuestas de modelos simuladas por HTTP local. En otros dos quedó pendiente la entrega de una notificación por HTTPS a un receptor público. Estos límites evitan consumir servicios comerciales y enviar datos de prueba fuera del equipo.

| Paquete | Completos | Parciales | Total |
| --- | ---: | ---: | ---: |
| Python | 19 | 5 | 24 |
| TypeScript | 18 | 4 | 22 |

## Para empezar

La [guía en español](../../../README_ES.md#probar-una-función-sin-abrir-un-servidor) muestra cómo llamar directamente a la función, probar el agente en memoria y usar HTTP. La función y el cliente local devolvieron `Hola, Ana!`. Las dos guías de inicio funcionaron por HTTP en Python y TypeScript con los paquetes recién instalados.

Para experimentar en el repositorio, ejecutá `make setup` una vez para Python o `make setup-ts` para TypeScript. Los ejercicios 09 prueban funciones sin que tengas que arrancar un servidor.

```sh
packages/python/.venv/bin/python packages/python/examples/09_testing.py
```

```sh
cd packages/typescript
npx tsx examples/09_testing.ts
```

## Paquete de Python

| Archivo | Alcance | Resultado observado |
| --- | --- | --- |
| [01_hello_world.py](../../../packages/python/examples/01_hello_world.py) | Completo | Saludo por defecto, saludo personalizado a Ana con el CLI y doctor correctos. |
| [02_calculator.py](../../../packages/python/examples/02_calculator.py) | Completo | CLI sumó 5 + 3. Verifiqué las otras tres operaciones, división por cero y ayuda en texto libre. |
| [03_async_agent.py](../../../packages/python/examples/03_async_agent.py) | Completo | Espera y consulta HTTP a su propia tarjeta. Dos consultas locales concurrentes completadas. |
| [04_multi_agent/finance_agent.py](../../../packages/python/examples/04_multi_agent/finance_agent.py) | Completo | Clasificó taxi y café. El lote y el análisis coincidieron en un total de 15. |
| [04_multi_agent/reporter_agent.py](../../../packages/python/examples/04_multi_agent/reporter_agent.py) | Completo | El informe delegado y el resumen devolvieron dos transacciones por 15. |
| [04_multi_agent/run_demo.py](../../../packages/python/examples/04_multi_agent/run_demo.py) | Completo | El cliente ejecutó categorización, análisis e informe contra ambos servidores. |
| [05_with_llm.py](../../../packages/python/examples/05_with_llm.py) | Parcial | OpenAI 3.42.1 directo. Verifiqué el error sin credenciales y cuatro habilidades con respuestas HTTP locales simuladas. Sin inferencia externa. |
| [06_pydantic_models.py](../../../packages/python/examples/06_pydantic_models.py) | Completo | Alta por CLI con JSON, listado y búsqueda de usuario existente y ausente. Pydantic rechazó datos inválidos. |
| [06_task_handle_discovery.py](../../../packages/python/examples/06_task_handle_discovery.py) | Completo | Descubrimiento DataAgent, respuesta Sunny y consulta GetTask con el ID de la tarea completada. |
| [07_client_streaming.py](../../../packages/python/examples/07_client_streaming.py) | Completo | StoryAgent transmitió el cuento palabra a palabra. DisplayAgent devolvió el texto completo. |
| [07_middleware.py](../../../packages/python/examples/07_middleware.py) | Completo | Las operaciones rápida y lenta devolvieron resultados y el middleware registró sus tiempos. |
| [08_streaming.py](../../../packages/python/examples/08_streaming.py) | Completo | SSE de conteo, escritura por carácter y respuesta simulada. Los tres terminaron en COMPLETED. |
| [09_testing.py](../../../packages/python/examples/09_testing.py) | Completo | Ejecutó sus cinco pruebas con AgentTestClient, incluida la división por cero y la lista de habilidades. |
| [10_file_handling.py](../../../packages/python/examples/10_file_handling.py) | Completo | Partes nativas raw y data. Resumen, suma 12, tamaño de archivo y reporte con texto y datos. |
| [11_task_tracking.py](../../../packages/python/examples/11_task_tracking.py) | Completo | Progreso SSE 0, 50 y 100 %. GetTask confirmó COMPLETED. Importó tres elementos. |
| [12_with_auth.py](../../../packages/python/examples/12_with_auth.py) | Completo | Sin clave respondió 401. Con la clave ficticia del ejemplo accedí a ambas habilidades. |
| [13_mcp_tools.py](../../../packages/python/examples/13_mcp_tools.py) | Completo | El propio ejemplo inició FastMCP. Listó web_search y el CLI devolvió Model Context Protocol. |
| [14_multi_agent_network.py](../../../packages/python/examples/14_multi_agent_network.py) | Completo | Tres agentes. El plan incluyó clima y dos hoteles de NYC. También comparó NYC con Tokio. |
| [15_llm_openai.py](../../../packages/python/examples/15_llm_openai.py) | Parcial | OpenAI 3.42.1. Verifiqué el error sin credenciales y tres habilidades, incluido streaming con respuestas HTTP locales simuladas. Sin inferencia externa. |
| [16_llm_anthropic.py](../../../packages/python/examples/16_llm_anthropic.py) | Parcial | Anthropic 1.17.0. Verifiqué el error sin credenciales y tres habilidades, incluido streaming con respuestas HTTP locales simuladas. Sin inferencia externa. |
| [17_llm_bedrock.py](../../../packages/python/examples/17_llm_bedrock.py) | Parcial | Bedrock con boto3 1.44.21. Verifiqué el error sin credenciales y tres habilidades, incluido streaming con respuestas HTTP locales simuladas. Sin inferencia externa. |
| [18_per_task_push.py](../../../packages/python/examples/18_per_task_push.py) | Parcial | Autenticación y tarea SSE correctas. El cliente recibió el rechazo esperado de la URL local. No se probó la entrega de un webhook HTTPS público. |
| [19_capability_negotiation.py](../../../packages/python/examples/19_capability_negotiation.py) | Completo | Dos especialistas y orquestador. Resumió dos frases, eligió AnalystAgent y confirmó dos palabras y tarea completada. |
| [20_streaming_negotiation.py](../../../packages/python/examples/20_streaming_negotiation.py) | Completo | Roles proposal y review. Seis ofertas con acuerdo en 100 y negociación SSE sin acuerdo con presupuesto de 99. La UI se evalúa por separado. |

## Paquete de TypeScript

| Archivo | Alcance | Resultado observado |
| --- | --- | --- |
| [01_hello_world.ts](../../../packages/typescript/examples/01_hello_world.ts) | Completo | Dos solicitudes HTTP devolvieron «Hello, World!» y «Hello, Ana!». |
| [02_calculator.ts](../../../packages/typescript/examples/02_calculator.ts) | Completo | Suma, resta, producto y división correctos. Se rechazaron división por cero y un operando de texto. |
| [03_async_agent.ts](../../../packages/typescript/examples/03_async_agent.ts) | Completo | Espera asíncrona, lectura de JSON desde un servidor local y ejecución de los dos hooks de ciclo de vida. |
| [04_multi_agent/finance_agent.ts](../../../packages/typescript/examples/04_multi_agent/finance_agent.ts) | Completo | Precio de ejemplo, símbolo desconocido y cartera por USD 5522,45 verificados por HTTP. |
| [04_multi_agent/reporter_agent.ts](../../../packages/typescript/examples/04_multi_agent/reporter_agent.ts) | Completo | El servidor devolvió informes Markdown y una tabla formateada con datos de prueba. |
| [04_multi_agent/run_demo.ts](../../../packages/typescript/examples/04_multi_agent/run_demo.ts) | Completo | El cliente consultó dos procesos reales por HTTP, sumó precios de ejemplo y recibió el informe de USD 5522,45. |
| [05_with_llm.ts](../../../packages/typescript/examples/05_with_llm.ts) | Parcial | SDK real de OpenAI 6.41.0 contra proveedor HTTP local. Se verificaron chat, summarize y el error sin credenciales. Sin servicio externo. |
| [06_task_handle_discovery.ts](../../../packages/typescript/examples/06_task_handle_discovery.ts) | Completo | Dos procesos, descubrimiento, delegación y consulta del identificador de tarea. Recuperó dos usuarios y el estado completado. |
| [06_typed_models.ts](../../../packages/typescript/examples/06_typed_models.ts) | Completo | Validación, alta, listado, búsqueda sin distinguir mayúsculas y respuesta JSON null cuando no existe el usuario. |
| [07_middleware.ts](../../../packages/typescript/examples/07_middleware.ts) | Completo | Ambas operaciones respondieron y el middleware registró el nombre de cada función y la duración. |
| [08_per_task_push.ts](../../../packages/typescript/examples/08_per_task_push.ts) | Parcial | La ejecución local autenticada creó, pausó y reanudó la tarea hasta HELLO WORLD. Sin suscripción ni entrega al receptor HTTPS público opcional. |
| [08_streaming.ts](../../../packages/typescript/examples/08_streaming.ts) | Completo | Tres secuencias SSE completas. Contador, texto carácter por carácter y respuesta simulada por palabras. |
| [09_testing.ts](../../../packages/typescript/examples/09_testing.ts) | Completo | El proceso de pruebas de AgentTestClient terminó con código 0 tras verificar operaciones, entradas erróneas y tarjeta. |
| [10_webhooks.ts](../../../packages/typescript/examples/10_webhooks.ts) | Completo | El receptor local recibió tres POST con resultado final, avance del 50 % y avance del 100 %. También se ejecutó onComplete. |
| [11_human_in_the_loop.ts](../../../packages/typescript/examples/11_human_in_the_loop.ts) | Completo | Asistente de perfil en cuatro turnos con el mismo identificador y estado A2A de espera. Simulación de vuelo confirmada y cancelada. |
| [12_file_handling.ts](../../../packages/typescript/examples/12_file_handling.ts) | Completo | Partes A2A en las cuatro habilidades. Texto de un archivo, suma 8, informe mixto, longitud binaria y rechazo de una URL sin descargarla. |
| [13_task_tracking.ts](../../../packages/typescript/examples/13_task_tracking.ts) | Completo | Ambas tareas emitieron por SSE progreso real del 0 %, 50 % y 100 %, un artefacto y el estado final confirmado por GetTask. |
| [14_with_auth.ts](../../../packages/typescript/examples/14_with_auth.ts) | Completo | La petición sin autenticación recibió HTTP 401 y ambas habilidades funcionaron con la clave ficticia del ejemplo. |
| [15_llm_openai.ts](../../../packages/typescript/examples/15_llm_openai.ts) | Parcial | SDK real de OpenAI 6.41.0 contra proveedor HTTP local. Se verificaron chat, summarize, translate, stream_chat y el error sin credenciales. Sin servicio externo. |
| [16_llm_anthropic.ts](../../../packages/typescript/examples/16_llm_anthropic.ts) | Parcial | SDK real de Anthropic 0.101.0 contra proveedor HTTP local. Se verificaron analyze, code_review, chat y el error sin credenciales. Sin servicio externo. |
| [17_multi_agent_network.ts](../../../packages/typescript/examples/17_multi_agent_network.ts) | Completo | Tres procesos reales por HTTP. El orquestador descubrió dos agentes, combinó clima y hoteles simulados y consultó alertas. |
| [18_client_streaming.ts](../../../packages/typescript/examples/18_client_streaming.ts) | Completo | Dos procesos, consumo del flujo SSE de palabras por el cliente y devolución del relato reconstruido completo. |

## Proyectos y demostraciones adicionales

Estas pruebas se cuentan por separado. Las siete suites de ejemplos Lite de Python suman 54 pruebas. Se ejecutó cada archivo en su propio proceso porque varios ejemplos usan el mismo nombre de módulo.

| Proyecto | Qué se verificó |
| --- | --- |
| [Saludo](../../../examples/python/01_hello_world_lite/agent.py) | 4 pruebas de saludo, nombres, registro y tarjeta. |
| [Calculadora](../../../examples/python/02_calculator_lite/agent.py) | 9 pruebas de operaciones y errores. |
| [Archivos](../../../examples/python/03_file_handling_lite/agent.py) | 3 pruebas de archivos, datos y respuestas con varias partes. |
| [Autenticación](../../../examples/python/05_auth_lite/agent.py) | 11 pruebas de acceso y rechazo. |
| [Streaming](../../../examples/python/06_streaming_lite/agent.py) | 6 pruebas de respuestas progresivas. |
| [Ejemplo 11](../../../examples/python/11_battleship_lite/) | 19 pruebas locales. Se probó también la coordinación entre agentes durante cuatro turnos. Para la variante de Gemini se simuló la respuesta del modelo. |
| [Persistencia en Python](../../../examples/python/12_production_path/main.py) | Mensaje, tarea, streaming y recuperación desde SQLite después de reiniciar y rotar la clave. |
| [Revisor](../../../examples/python/13_release_reviewer/) | 20 de 20 casos grabados con cada verificador, Python y TypeScript. El resumen opcional de Gemini usó una respuesta simulada. |
| [Compras](../../../examples/python/14_procurement_lite/) | 2 pruebas locales. Aprobación y rechazo con respuestas simuladas de Gemini. |
| [Persistencia en TypeScript](../../../examples/typescript/10_persistence_lite/agent.ts) | Comprobación de tipos, eco y suma diferida por HTTP. |
| [Inicio y persistencia en TypeScript](../../../examples/typescript/11_production_path/) | Comprobación de tipos, mensaje, tarea, streaming y autenticación. Diez pasos guardados en PostgreSQL y relectura de la misma tarea tras reiniciar. |
| [Demostraciones en vivo](../../../packages/python/examples/live_demos/) | Negociación con y sin acuerdo. Aprobación, revisión y rechazo con el mismo identificador de tarea. |

Las pruebas de las interfaces web cubren sus llamadas locales. El diseño visual y las interacciones completas en el navegador quedaron fuera de esta revisión.
### Nueve proyectos comparativos y sus archivos auxiliares

| Archivo | Alcance | Resultado observado |
| --- | --- | --- |
| [01_hello_world_google/main.py](../../../examples/python/01_hello_world_google/main.py) | Completo | Saludo por JSON-RPC y REST con una respuesta validada en cada transporte. |
| [01_hello_world_google/test_client.py](../../../examples/python/01_hello_world_google/test_client.py) | Completo | Cliente ejecutado contra un agente local con tres respuestas verificadas, incluida la entrada vacía. |
| [02_calculator_google/main.py](../../../examples/python/02_calculator_google/main.py) | Completo | Multiplicación, consulta GetTask y rechazo de división por cero y operandos de texto. |
| [02_calculator_google/test_calculator.py](../../../examples/python/02_calculator_google/test_calculator.py) | Completo | Pasaron las 12 pruebas, incluidas cinco operaciones y casos de error. |
| [03_file_handling_google/main.py](../../../examples/python/03_file_handling_google/main.py) | Completo | Análisis de bytes, conversión a mayúsculas, pedido de informe CSV con datos nativos y rechazo de formato inválido. |
| [05_auth_google/main.py](../../../examples/python/05_auth_google/main.py) | Completo | Acceso público y rechazo de datos protegidos sin autenticación. |
| [05_auth_google/test_client.py](../../../examples/python/05_auth_google/test_client.py) | Completo | Siete escenarios con claves ficticias del ejemplo, permisos de administrador, accesos y rechazos comprobados. |
| [06_streaming_google/main.py](../../../examples/python/06_streaming_google/main.py) | Completo | Se recibieron por SSE los tres números en orden, el marcador de fin y el estado final. Se validó también el rechazo de una habilidad desconocida. |
| [08_llm_integration_google/llm_client.py](../../../examples/python/08_llm_integration_google/llm_client.py) | Parcial | Streaming directo de ambos SDK con eventos SSE locales. Sin tráfico a servicios comerciales. |
| [08_llm_integration_google/main.py](../../../examples/python/08_llm_integration_google/main.py) | Parcial | Información, falta de configuración, memoria, chat y herramienta de cálculo. SDK reales de OpenAI y Anthropic con respuestas HTTP locales, sin servicio comercial. |
| [08_llm_integration_lite/agent.py](../../../examples/python/08_llm_integration_lite/agent.py) | Parcial | Información sin clave, chat y streaming SSE de ambos proveedores. SDK reales con respuestas HTTP locales, sin servicio comercial. |
| [09_human_in_loop_lite/agent.py](../../../examples/python/09_human_in_loop_lite/agent.py) | Completo | Dos fases de compra, transferencia y borrado simulados, más aprobación, revisión y rechazo de documentos. Se validó que el texto false no habilite acciones. |
| [10_persistence_lite/agent.py](../../../examples/python/10_persistence_lite/agent.py) | Completo | Eco y suma aplazada con almacenamiento en memoria. Se comprobaron ambos avisos en consola y dos entregas firmadas a un webhook local. No hay base de datos persistente. |

[Resultados de las pruebas técnicas](README.md) · [Guía de los ejemplos](../../../examples/README.md)
