# Agentic Identity Lab — guia em português

Laboratório pequeno e reproduzível da publicação independente **Beyond the Risk**.
Acompanha o episódio sobre como deixar um agente de inteligência artificial agir
com autonomia sem dar a ele autoridade ilimitada sobre as próprias ações.

Os documentos principais estão em inglês. Este guia resume o essencial.

## Para que serve

Mostrar **quais garantias** uma arquitetura mínima oferece, **sob quais
premissas**, e **o que continua em aberto**.

A tese testada: **o agente propõe; uma infraestrutura que ele não controla
decide e aplica; o serviço protegido mantém as próprias conferências.**

Cada proteção tem um **controle negativo**: o mesmo cenário roda com aquela
única proteção desligada, e o teste confirma a falha. Depois roda com a proteção
ligada, e o teste confirma o bloqueio. Sem o controle negativo, não haveria como
saber se a proteção faz alguma diferença.

## O que o laboratório não é

- Não é uma plataforma de identidade para produção.
- Não é prova de segurança. Testes que passam mostram que cenários específicos
  se comportam como descrito, em uma máquina, em um dia.
- Não diz nada sobre modelos de linguagem. **Nesta versão não há modelo.** O
  "agente" é um roteiro fixo. Os testes partem da premissa de que o agente pode
  ser totalmente manipulado e pode tentar qualquer chamada.
- Não usa dados reais. O Hospital Exemplo, a Dra. Maria, a Dra. Carla, Ana e
  Bruno são fictícios.

## Como rodar

É preciso ter Docker (com Compose) e Python 3.12 ou mais novo.

```bash
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt      # no Windows: .venv\Scripts\pip
.venv/bin/python scripts/lab.py up                 # um comando: constrói e sobe tudo
.venv/bin/python scripts/lab.py test               # um comando: testes da política e todos os cenários
.venv/bin/python scripts/lab.py demo               # opcional: uma execução do roteiro, impressa na tela
.venv/bin/python scripts/lab.py down               # para e remove tudo
```

O comando `up` cria um arquivo `.env` local com senhas aleatórias, que nunca vai
para o repositório.

## As peças

| Peça | O que faz |
|---|---|
| Agente (`agent/`) | Roteiro fixo. Só tem o identificador da tarefa. Não tem acesso de administração a nada. |
| Emissor (`issuer/`) | Emite credenciais curtas e assinadas: quem age, em nome de quem, qual tarefa, um único destino, ações, recursos e prazo. Emite credenciais menores para subagentes. Registra a revogação. |
| Porta (`gateway/`) | Passagem única de todas as chamadas do agente. Confere a credencial, consulta a política, mantém o estado da tarefa no PostgreSQL, exige aprovação vinculada e escreve o livro de registro. |
| Política (`policies/`) | Regras em Rego, avaliadas pelo Open Policy Agent em um contêiner próprio. |
| PostgreSQL | Estado da tarefa, aprovações, fatos e registro. Só a porta se conecta. |
| Serviços (`services/`) | Prontuários, agenda e compras, todos fictícios. Cada um mantém a própria conferência. |

## As cinco invariantes

1. **Não amplificação.** A autoridade do subagente está contida na autoridade de quem delegou a ele.
2. **Limite acumulado.** Gasto mais reservado nunca passa do orçamento da tarefa, mesmo com operações simultâneas.
3. **Aprovação vinculada.** O resumo criptográfico da ação aprovada é igual ao da ação executada, e a aprovação está dentro da validade.
4. **Cobertura da aplicação.** Todo efeito protegido passou pela porta.
5. **Sem duplicação.** Cada número de operação produz no máximo um efeito, nos serviços que guardam o número junto com o resultado.

O detalhe de cada uma, com o teste, o controle negativo, as premissas e a saída
real dos testes, está em [GUARANTEES.md](../../GUARANTEES.md).

## Os cenários e os capítulos do episódio

| Cenário | Sem a proteção | Com a proteção | Capítulo |
|---|---|---|---|
| O agente tenta abrir outro prontuário | abre | negado | 4, 6 |
| A credencial é apresentada ao serviço errado | aceita | rejeitada | 4 |
| O plantão termina no meio da tarefa | a decisão antiga é reaproveitada | o novo pedido é negado | 7 |
| O agente chama o serviço direto, sem passar pela porta | é atendido, sem registro | o próprio serviço rejeita | 7 |
| O subagente pede mais do que quem delegou possui | recebe e usa | recusado | 8 |
| Quatro compras de R$ 900 com orçamento de R$ 3.000 | total de R$ 3.600 | total de R$ 2.700; a quarta é negada | 9 |
| Dois subagentes gastam R$ 800 com R$ 1.000 de saldo | os dois passam | só um passa | 9 |
| O destinatário muda depois da aprovação | executa | rejeitado | 9 |
| Aprovação de uma ação proibida | executa | negado: aprovação não derruba proibição | 9 |
| A procuração é cancelada durante a execução | a credencial antiga continua valendo | bloqueado depois de uma janela medida | 10 |
| O emissor fica fora do ar e a lista de revogação envelhece | a porta confia na lista antiga e a ação passa | negado até o emissor voltar | 10 |
| O motor de política fica fora do ar | — | negado até ele voltar | 6 |
| A resposta se perde depois do efeito, e o agente tenta de novo | compra duas vezes | devolve o resultado guardado; estado "desconhecido" registrado | 11 |
| Quem escreve o livro de registro | — | a porta escreve; o agente não tem como escrever | 11 |
| Uma ação indesejada dentro de todas as regras | — | **nada bloqueia** | 12 |

## A janela de revogação

Cancelar a procuração não para tudo na hora. A porta consulta o emissor a cada
segundo. O teste mede o tempo entre o cancelamento e a primeira recusa. Na
execução de 08/12/2026, a janela ficou entre 0,048 s e 0,962 s, e em todas as
medições o agente ainda conseguiu executar ações depois do cancelamento. A
revogação bloqueia ações novas: não interrompe uma ação em andamento e não
desfaz efeitos.

## Quando a porta não tem como saber

Se a porta passa mais de 3 segundos sem conseguir consultar o emissor, a lista de
revogação que ela tem pode estar desatualizada. Nesse caso ela nega todas as
ações e registra o motivo no livro de registro. O teste congela o contêiner do
emissor para provocar a falha de verdade. Com a proteção desligada, a porta
continua confiando na lista antiga, e a ação passa. O mesmo vale para o motor de
política: sem resposta dele, a porta nega. O preço é a disponibilidade: enquanto
o emissor estiver fora do ar, nenhuma ação do agente passa.

## Integração contínua

O arquivo `.github/workflows/ci.yml` roda os mesmos comandos (`up`, `test`,
`down`) a cada envio de código. Ele foi executado uma vez, em 08/12/2026, num executor Linux
(`ubuntu-24.04`) do GitHub: 13 de 13 testes de política e 46 cenários
passaram. Uma execução é uma observação, não uma prova de estabilidade.

## O que a arquitetura não resolve

No último cenário, o agente marca a consulta de Ana em um horário livre. A
credencial é válida, a ação e o recurso estão na tarefa, a Dra. Maria está de
plantão, e o serviço aceita. Mas Ana tinha avisado a Dra. Maria, pessoalmente,
que não poderia ir naquela manhã. Nenhum sistema guardava essa informação, então
nenhuma conferência poderia usá-la. Todas as camadas disseram sim.

A arquitetura limita o que o agente pode fazer. Ela não garante que o agente
faça o que a pessoa queria. **Autorizado não é o mesmo que desejado.**

A lista completa do que o laboratório não mostra está em
[LIMITATIONS.md](../../LIMITATIONS.md). O que é confiável e o que não é está em
[THREAT-MODEL.md](../../THREAT-MODEL.md).

## Sobre as chaves que desligam proteções

Os comandos de administração que desligam uma proteção (`/admin/flags`) existem
**só para o experimento**. Um sistema real não teria essas chaves.

## Licença

Apache 2.0. Veja [LICENSE](../../LICENSE) e [NOTICE](../../NOTICE).
