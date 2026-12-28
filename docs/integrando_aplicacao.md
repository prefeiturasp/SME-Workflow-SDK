# Integração com a aplicação

Este guia apresenta como integrar o SME Workflow SDK a uma aplicação consumidora, utilizando o runtime e o decorator `@workflow` para processar transições de estado.

O SDK valida as transições configuradas e gera o resultado da execução. A aplicação consumidora continua responsável pela atualização e persistência dos dados e pelas demais operações específicas da aplicação.

## 1. Inicialização do SDK

A inicialização deve ocorrer durante a inicialização da aplicação, antes de qualquer operação que utilize o workflow.

```python
from sme_workflow_sdk import configure

configure("workflow.yaml")
```

Durante `configure()`, o SDK carrega e valida o YAML e instancia o motor de workflow. A chamada com o mesmo caminho é idempotente. Se o runtime estiver ativo com outro caminho, será lançada `RuntimeError`.

Os módulos que contêm métodos decorados precisam ser importados pelo fluxo normal da aplicação antes da utilização desses métodos. O registro ocorre quando o Python executa o decorator durante a importação; o SDK não descobre nem importa esses módulos automaticamente.

## 2. Declarando métodos com `@workflow`

Associe o método ao estado e à ação correspondentes no YAML:

```python
from sme_workflow_sdk.integracao import workflow

class SolicitacaoService:
    @workflow(estado="pendente", acao="aprovar")
    def aprovar(self, *, resultado_workflow, solicitacao):
        return resultado_workflow
```

O decorator recebe `estado` e `acao` na declaração. Na chamada do método, a aplicação deve informar o estado atual e o autor da operação:

```python
resultado = servico.aprovar(
    estado=solicitacao.status,
    autor=str(usuario.id),
    solicitacao=solicitacao,
)
```

O decorator compara o estado recebido com o estado declarado. Em seguida, aciona automaticamente `processar_transicao()` utilizando o estado, a ação declarada e o autor. O resultado do processamento é disponibilizado ao método original pelo argumento `resultado_workflow`.

A aplicação não deve informar `acao` nem `resultado_workflow` na chamada do método, pois esses valores são controlados pelo decorator.

## 3. Comportamento do processamento

O `MotorWorkflow.processar_transicao()` retorna um dicionário somente quando a transição é processada com sucesso, com `sucesso=True`. Nesse caso, o decorator injeta esse dicionário em `resultado_workflow`, executa o método original e devolve à aplicação o retorno desse método.

Se ocorrer uma falha na validação ou no processamento da transição, o motor lança uma exceção. Nesse caso, o método original não é executado e a exceção é propagada ao chamador. O wrapper também verifica defensivamente se o resultado recebido contém `sucesso=False`, mas esse não é o comportamento de falha do `MotorWorkflow` atual.

Se o estado informado for diferente do estado declarado no decorator, será lançada `EstadoWorkflowIncompativelError`. Se o runtime não estiver inicializado, a chamada falhará com `RuntimeError`.

## 4. Registro das declarações

Quando um módulo contendo um método decorado é importado, a associação entre estado, ação e método é registrada no registro centralizado do SDK.

O registro:

- Permite a mesma ação em estados diferentes.
- Impede métodos diferentes para a mesma combinação de estado e ação.
- Trata o registro repetido da mesma função para a mesma combinação como idempotente.
- Armazena a função original, sem instanciar serviços da aplicação consumidora.

O registro não realiza descoberta ou importação automática dos módulos da aplicação.

## 5. Atualizando o estado da entidade

O SDK não altera o estado persistido da entidade e não realiza operações de banco de dados. A aplicação consumidora deve utilizar o resultado recebido para atualizar e persistir a entidade:

```python
if resultado_workflow["sucesso"]:
    solicitacao.status = resultado_workflow["proximo_estado"]
    solicitacao.save()
```

O resultado disponibilizado em `resultado_workflow` contém, entre outras informações, `estado_anterior`, `acao`, `proximo_estado`, `terminal`, `sucesso`, `autor`, `inicio` e `fim`. Os campos `inicio` e `fim` são objetos `datetime`.

## 6. Exemplo completo

```python
from sme_workflow_sdk import configure
from sme_workflow_sdk.integracao import workflow


class SolicitacaoService:
    @workflow(estado="pendente", acao="aprovar")
    def aprovar(self, *, resultado_workflow, solicitacao):
        # Regras de negócio específicas da aplicação.
        self.validar_aprovacao(solicitacao, usuario)
        if resultado_workflow["sucesso"]:
            solicitacao.status = resultado_workflow["proximo_estado"]
            solicitacao.save()
        return resultado_workflow


configure("workflow.yaml")
servico = SolicitacaoService()
resultado = servico.aprovar(
    estado=solicitacao.status,
    autor=str(usuario.id),
    solicitacao=solicitacao,
)
```

O exemplo pressupõe que o módulo que contém `SolicitacaoService` já tenha sido importado pelo fluxo normal da aplicação, para que o decorator tenha sido executado. O argumento `autor` é consumido pelo decorator e não faz parte da assinatura do método original.

## 7. Encerrando o runtime

Utilize `shutdown()` para encerrar o runtime e remover a referência global ao motor:

```python
from sme_workflow_sdk import shutdown

shutdown()
```

Após o encerramento, as chamadas aos métodos decorados não poderão processar transições até que `configure()` inicialize o runtime novamente.

## 8. Responsabilidades da integração

A integração deve respeitar a separação de responsabilidades entre o SDK e a aplicação consumidora.

| Responsabilidade | Responsável |
|---|---|
| Declarar associações entre métodos, estados e ações | Aplicação, por meio de `@workflow` |
| Registrar as declarações | SDK |
| Importar os módulos que contêm declarações decoradas | Aplicação consumidora |
| Validar a compatibilidade do estado informado | SDK, pelo decorator |
| Executar regras de negócio | Aplicação consumidora |
| Solicitar o processamento da transição | SDK, pelo decorator |
| Validar a ação e resolver a transição | SDK, pelo motor |
| Atualizar e persistir a entidade | Aplicação consumidora |
| Registrar histórico, auditoria e notificações | Aplicação consumidora |

Para conhecer os detalhes das classes e métodos utilizados neste guia, consulte a [Referência da API](api/index.rst).

Consulte também [Configurando o workflow](configurando_workflow.md) e [Tratamento de exceções](tratamento_excecoes.md).
