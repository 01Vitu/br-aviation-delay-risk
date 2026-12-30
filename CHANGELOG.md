# Notas de versão

## v1.0.0 · Pontualidade aérea no Brasil

Validação local concluída com 93 testes aprovados e 13 avisos.

- Painel em português com resumo executivo e quatro páginas analíticas.
- Exportação dos agregados para implantação independente do ambiente de modelagem.
- Indicadores nacionais, distribuição dos atrasos nas rotas, efeito cascata,
  clima, calendário, política de alertas, calibração, drift e SHAP.
- Manifesto de integridade e testes de renderização com os artefatos reais.
- Testes de clone limpo no GitHub Actions, captura manual das cinco telas e
  gráfico de atrasos no README. Código sob licença MIT.

### Verificações antes da tag

1. Execute os testes sintéticos e exporte o pacote conforme o [README](README.md).
2. Rode o gate completo e confira a navegação e os filtros no navegador.
3. Inclua no Git o pacote, o manifesto, as dependências do painel e a configuração
   de tema. Verifique que dados brutos, partições, modelos e instruções locais
   não entraram no commit.
4. Se `AGENTS.md` já estiver no índice, use `git rm --cached --ignore-unmatch -- AGENTS.md`.
   Isso mantém a cópia local. Revise também o histórico antes de torná-lo público.
5. Após o commit e a validação, crie a tag anotada com
   `git tag -a v1.0.0 -m "Pontualidade aérea no Brasil 2022–2025"`.
   A publicação remota é separada.

### Limitações

O simulador descreve cenários históricos, com efetividade hipotética das ações.
Os dados meteorológicos não têm hora de publicação verificável. O limiar de
alerta foi escolhido em 2024 e permanece fixo na avaliação de 2025.
