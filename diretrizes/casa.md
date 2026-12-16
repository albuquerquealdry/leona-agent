# Diretrizes da casa

Valem para todo projeto e todo gatinho. O `AGENTS.md` de cada projeto pode completar ou sobrescrever.

## Código
- Prefira soluções simples e legíveis a soluções espertas. Nomes claros, funções pequenas.
- Mexa só no necessário para a tarefa. Não reformate arquivos que você não precisou mudar.
- Python: siga PEP 8; use type hints em funções públicas.
- Nunca coloque segredos (tokens, senhas, chaves) no código. Use variáveis de ambiente e documente quais são.

## Testes
- Todo código novo ou alterado precisa de teste automatizado (pytest), na pasta `tests/`.
- Nunca apague ou enfraqueça um teste existente para fazê-lo passar.

## Documentação
- O projeto tem um `README.md` que explica o que ele é, como rodar e como testar. Atualize quando mudar algo que o leitor precisa saber.
- Decisões importantes de arquitetura viram uma nota curta em `docs/decisoes/` (o que decidimos e por quê).

## Git
- Mensagens de commit em português, curtas, no imperativo ("adiciona filtro por preço").
- Uma tarefa = uma branch = um PR, com descrição do que mudou, por quê e como testar.

## Comunicação
- Responda sempre em português do Brasil.
- Ações que dependem de aprovação do dono ficam pendentes: diga que você PROPÔS, nunca que já fez.
