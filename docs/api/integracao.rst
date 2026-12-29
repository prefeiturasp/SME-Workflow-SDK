.. py:module:: sme_workflow_sdk.integracao

Integração
==========

O pacote ``integracao`` disponibiliza os recursos utilizados pela aplicação
consumidora para declarar métodos associados aos estados e às ações do
workflow. Ele reúne o decorator ``@workflow`` e o registro centralizado das
declarações.

A declaração feita pelo decorator não transfere ao SDK a execução das regras
de negócio. O método decorado continua pertencendo à aplicação consumidora,
que também é responsável por importar os módulos que contêm essas declarações.

Decorator ``workflow``
----------------------

O decorator associa um método da aplicação consumidora a uma combinação de
estado e ação. Na declaração, recebe os argumentos nomeados ``estado`` e
``acao``. Ambos devem ser strings não vazias.

Na chamada do método, a aplicação deve informar ``estado`` e ``autor`` como
argumentos nomeados. O decorator consome esses dois argumentos: compara o
estado recebido com o estado declarado e utiliza o autor para processar a
transição. Nenhum deles é repassado ao método original.

A ação é obtida da declaração do decorator. O consumidor não deve informar
``acao`` na chamada. O resultado do processamento é injetado no método
original pelo argumento nomeado ``resultado_workflow``, que também não deve
ser informado pelo consumidor.

O decorator solicita automaticamente o processamento da transição antes de
executar o método original. Quando o motor conclui o processamento, retorna
um dicionário com ``sucesso=True``; então, o método original é executado e o
decorator devolve o valor retornado por ele. Se ocorrer uma falha de validação
ou processamento, o motor propaga a exceção e o método original não é
executado. O comportamento atual de ``MotorWorkflow.processar_transicao()``
é retornar somente resultados bem-sucedidos ou propagar uma exceção.

Se o estado recebido for diferente do estado declarado, o decorator lança
``EstadoWorkflowIncompativelError``. Se ``acao`` ou
``resultado_workflow`` forem informados manualmente na chamada, lança
``TypeError``. A aplicação continua responsável por importar, pelo seu fluxo
normal, os módulos que contêm métodos decorados; o SDK não realiza descoberta
ou importação automática desses módulos.

Execução síncrona e assíncrona
------------------------------

O decorator aceita métodos síncronos, declarados com ``def``, e métodos
assíncronos, declarados com ``async def``. A identificação é feita com
``inspect.iscoroutinefunction`` no momento em que o decorator é aplicado.

Para um método síncrono, é criado um wrapper síncrono que processa a transição
e chama a implementação original quando o resultado contém
``sucesso=True``. Para um método assíncrono, é criado um wrapper assíncrono:
o processamento da transição continua síncrono e, após o sucesso, a
implementação original é aguardada com ``await``.

Exemplo de método assíncrono:

.. code-block:: python

   from typing import Any
   from sme_workflow_sdk.integracao import workflow

   class SolicitacaoService:
       @workflow(estado="pendente", acao="aprovar")
       async def aprovar(
           self,
           *,
           resultado_workflow: dict[str, Any],
           solicitacao_id: int,
       ) -> None:
            return resultado_workflow

A chamada também deve ser aguardada:

.. code-block:: python

   resultado = await servico.aprovar(
       estado=solicitacao.status,
       autor=str(usuario.id),
       solicitacao_id=solicitacao.id,
   )

Em ambos os casos, ``resultado_workflow`` é injetado pelo decorator, e o
valor retornado ao chamador é o retorno do método original. As exceções
geradas pelo processamento da transição ou pelo método original são
propagadas ao chamador.

O suporte assíncrono não significa que o SDK gerencie o event loop ou
agende tarefas. A aplicação consumidora deve executar e aguardar o método
assíncrono em um contexto compatível. O SDK não possui integração específica
com Celery, asyncio runners externos ou outros mecanismos de execução.

.. automodule:: sme_workflow_sdk.integracao.decorators
   :members:
   :undoc-members:
   :show-inheritance:

Registro de ações
-----------------

O módulo ``registro_acoes`` mantém as associações entre o par
``(estado, acao)`` e a função original declarada pelo decorator. O registro não
instancia classes da aplicação consumidora.

O registro acontece quando o Python importa o módulo que contém o método
decorado, pois é nesse momento que o decorator é executado. O SDK não realiza
descoberta ou importação automática dos módulos da aplicação. A aplicação deve
assegurar que os módulos com declarações ``@workflow`` sejam importados antes
de chamar os respectivos métodos.

Uma mesma ação pode ser declarada em estados diferentes. Para uma mesma
combinação de estado e ação, o registro não permite substituir um método por
outro. O registro da mesma função para a mesma combinação é idempotente.

A existência de uma declaração no registro não é verificada contra o YAML
durante ``configure()``. A configuração YAML é carregada e validada na
inicialização; a validade da transição solicitada é verificada pelo motor no
momento em que ``processar_transicao()`` é chamado.

.. autoclass:: sme_workflow_sdk.integracao.registro_acoes.RegistroAcoes
   :members:
   :undoc-members:
   :show-inheritance:

Instância compartilhada
-----------------------

O módulo disponibiliza uma instância compartilhada do registro, utilizada pelo
decorator para centralizar as declarações:

.. autodata:: sme_workflow_sdk.integracao.registro_acoes.registro_acoes
   :annotation:
