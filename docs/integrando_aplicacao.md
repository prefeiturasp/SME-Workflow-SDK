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

Associe o método ao estado e à ação correspondentes no YAML. O decorator identifica se o método original é síncrono (`def`) ou assíncrono (`async def`) e cria o wrapper compatível.

### 2.1. Método síncrono

Quando o método e a regra de negócio são síncronos, utilize `def` e faça a chamada sem `await`:

```python
from typing import Any

from sme_workflow_sdk.integracao import workflow


class SolicitacaoService:
    @workflow(estado="aguardando_analise", acao="aprovar")
    def aprovar(
        self,
        *,
        resultado_workflow: dict[str, Any],
        solicitacao_id: int,
    ) -> dict[str, Any]:
        executar_regra_negocio()
        return resultado_workflow


servico = SolicitacaoService()
resultado = servico.aprovar(
    estado=solicitacao.status,
    autor=str(usuario.id),
    solicitacao_id=solicitacao.id,
)
```

### 2.2. Método assíncrono com regra de negócio síncrona

O método decorado pode ser assíncrono mesmo que a regra de negócio chamada dentro dele seja síncrona. A regra é chamada normalmente, mas o método decorado deve ser aguardado:

```python
from typing import Any

from sme_workflow_sdk.integracao import workflow


class SolicitacaoService:
    @workflow(estado="aguardando_analise", acao="aprovar")
    async def aprovar(
        self,
        *,
        resultado_workflow: dict[str, Any],
        solicitacao_id: int,
    ) -> dict[str, Any]:
        executar_regra_negocio()
        return resultado_workflow


servico = SolicitacaoService()
resultado = await servico.aprovar(
    estado=solicitacao.status,
    autor=str(usuario.id),
    solicitacao_id=solicitacao.id,
)
```

### 2.3. Método assíncrono com regra de negócio assíncrona

Se a regra de negócio também for assíncrona, utilize `await` para aguardá-la. A chamada ao método decorado continua sendo feita com `await`:

```python
from typing import Any

from sme_workflow_sdk.integracao import workflow


class SolicitacaoService:
    @workflow(estado="aguardando_analise", acao="aprovar")
    async def aprovar(
        self,
        *,
        resultado_workflow: dict[str, Any],
        solicitacao_id: int,
    ) -> dict[str, Any]:
        await executar_regra_negocio()
        return resultado_workflow


servico = SolicitacaoService()
resultado = await servico.aprovar(
    estado=solicitacao.status,
    autor=str(usuario.id),
    solicitacao_id=solicitacao.id,
)
```

**Atenção à diferença:** a natureza do wrapper é determinada pela declaração do método decorado, e não pela natureza da regra de negócio chamada dentro dele. Portanto, `async def aprovar` sempre retorna uma coroutine e precisa ser aguardado, mesmo que `executar_regra_negocio()` seja síncrona. Nesse caso, a chamada síncrona é executada diretamente e pode bloquear o event loop se realizar uma operação demorada ou bloqueante.

## 3. Comportamento do processamento

Nos dois tipos de wrapper, o processamento da transição pelo SDK é síncrono e acontece antes da execução da regra de negócio. Quando o motor retorna com sucesso, o decorator injeta o dicionário em `resultado_workflow` e executa o método original.

- Para um método `def`, o wrapper chama o método original normalmente e devolve seu retorno.
- Para um método `async def`, o wrapper aguarda o método original com `await` e devolve seu retorno após a conclusão.
- Se ocorrer uma falha na validação ou no processamento da transição, a exceção é propagada e o método original não é executado.
- Se o método original lançar uma exceção, ela também é propagada ao chamador.

O `MotorWorkflow.processar_transicao()` retorna um dicionário somente quando a transição é processada com sucesso, com `sucesso=True`. O wrapper mantém uma verificação defensiva para um eventual resultado com `sucesso=False`, embora esse não seja o comportamento de falha do motor atual.

Se o estado informado for diferente do estado declarado no decorator, será lançada `EstadoWorkflowIncompativelError`. Se o runtime não estiver inicializado, a chamada falhará com `RuntimeError`.

### 3.1. Execução assíncrona e responsabilidade da aplicação

O SDK não cria nem gerencia um event loop. A aplicação consumidora deve chamar métodos `async def` a partir de uma função assíncrona ou de um mecanismo que saiba aguardar coroutines. Por exemplo, em código assíncrono, utilize `await servico.aprovar(...)`.

O suporte do decorator a `async def` não transforma automaticamente o método em uma tarefa Celery nem integra o SDK a um executor específico. Se a aplicação utilizar Celery ou outro mecanismo que espere tarefas síncronas, deverá fornecer a camada de integração responsável por executar e aguardar a coroutine. O gerenciamento do event loop e a integração com filas são responsabilidades da aplicação consumidora.

## 4. Registro das declarações

Quando um módulo contendo um método decorado é importado, a associação entre estado, ação e método é registrada no registro centralizado do SDK.

O registro:

- Permite a mesma ação em estados diferentes.
- Impede métodos diferentes para a mesma combinação de estado e ação.
- Trata o registro repetido da mesma função para a mesma combinação como idempotente.
- Armazena a função original, sem instanciar serviços da aplicação consumidora.

O registro não realiza descoberta ou importação automática dos módulos da aplicação.

## 5. Atualizando o estado da entidade

O SDK não altera o estado persistido da entidade e não realiza operações de banco de dados. A aplicação consumidora deve utilizar o resultado recebido para atualizar e persistir a entidade. O valor disponível em `resultado` é o retorno do método original; quando o método retorna `resultado_workflow`, esse valor contém os dados produzidos pelo motor:

```python
if resultado["sucesso"]:
    solicitacao.status = resultado["proximo_estado"]
    solicitacao.save()
```

O resultado disponibilizado em `resultado_workflow` contém, entre outras informações, `estado_anterior`, `acao`, `proximo_estado`, `terminal`, `sucesso`, `autor`, `inicio` e `fim`. Os campos `inicio` e `fim` são objetos `datetime`.

## 6. Exemplo completo

Consulte os exemplos das seções 2.1, 2.2 e 2.3 para ver a diferença entre métodos síncronos, métodos assíncronos com regra síncrona e métodos assíncronos com regra assíncrona.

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
