"""Decorators para declarar ações associadas aos estados do workflow."""

from collections.abc import Callable
from functools import wraps
from inspect import iscoroutinefunction
from typing import Any

from sme_workflow_sdk.excecoes.integracao import (
    DeclaracaoWorkflowInvalidaError,
    EstadoWorkflowIncompativelError,
)
from sme_workflow_sdk.integracao.registro_acoes import registro_acoes
from sme_workflow_sdk.runtime import get_workflow


def workflow(
    *, estado: str, acao: str
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Associa um método da aplicação consumidora a um estado e uma ação.

    Ao ser chamado, o decorator recebe o estado atual da entidade e a
    identificação do autor, solicita o processamento da transição ao runtime
    e executa o método original somente quando o motor retorna sucesso.

    O parâmetro ``estado`` é utilizado exclusivamente pelo decorator e não é
    repassado ao método original. O parâmetro ``autor`` também é utilizado
    pelo decorator para identificar o responsável pelo processamento da
    transição e não é repassado ao método original.

    A ação é definida exclusivamente na declaração do decorator e não deve
    ser informada novamente na chamada do método. O resultado do processamento
    é injetado automaticamente no método original pelo argumento
    ``resultado_workflow``, que não deve ser informado pelo consumidor.

    O método original é armazenado no registro centralizado, sem instanciar
    classes da aplicação consumidora. A validação de duplicidade é realizada
    pelo :class:`RegistroAcoes
    <sme_workflow_sdk.integracao.registro_acoes.RegistroAcoes>`.

    O decorator aceita métodos síncronos (``def``) e assíncronos
    (``async def``). Para métodos assíncronos, o processamento da transição
    ocorre de forma síncrona e, após o sucesso, o método original é aguardado
    com ``await``. Assim, o SDK não depende de um framework de execução
    assíncrona específico.

    Quando o motor conclui o processamento, retorna um dicionário com
    ``sucesso=True``. O método original é então executado e o decorator
    retorna o valor produzido por esse método. Se a validação ou o
    processamento da transição falhar, o motor propaga a exceção e o método
    original não é executado. O decorator também mantém uma verificação
    defensiva para não executar o método caso receba um resultado com
    ``sucesso=False``.

    Args:
        estado (str): Nome do estado do workflow ao qual o método será
            associado. Deve ser informado em cada chamada do método decorado.
        acao (str): Nome da ação do workflow executada pelo método. É definida
            na declaração do decorator.

    Raises:
        DeclaracaoWorkflowInvalidaError: Se o estado ou a ação não forem
            strings não vazias ou se o objeto decorado não for chamável.
        AcaoDuplicadaError: Se outro método já estiver registrado para a
            mesma combinação de estado e ação.
        EstadoWorkflowIncompativelError: Se o estado recebido na chamada for
            diferente do estado declarado no decorator.
        TypeError: Se ``acao`` ou ``resultado_workflow`` forem informados
            novamente na chamada do método.
        RuntimeError: Se o runtime não estiver configurado.

    Returns:
        Callable[..., Any]: Decorator que registra o método, processa a
        transição e executa a implementação original em caso de sucesso,
        preservando a natureza síncrona ou assíncrona do método decorado.

    Example:
        .. code-block:: python

            class SolicitacaoService:
                @workflow(estado="aberto", acao="aprovar")
                def aprovar(
                    self,
                    *,
                    resultado_workflow: dict[str, Any],
                    solicitacao: dict[str, Any],
                ) -> None:
                    solicitacao["status"] = (
                        resultado_workflow["proximo_estado"]
                    )

            servico = SolicitacaoService()
            resultado = servico.aprovar(
                estado=solicitacao["status"],
                autor=str(usuario.id),
                solicitacao=solicitacao,
            )

    """
    _validar_declaracao(estado, acao)
    return _criar_decorator(estado, acao)


def _validar_declaracao(estado: str, acao: str) -> None:
    """Valida os parâmetros informados na declaração do decorator.

    Verifica se ``estado`` e ``acao`` são strings que contêm ao menos um
    caractere diferente de espaço em branco. Essa validação ocorre no momento
    em que ``@workflow`` é declarado, antes do registro do método.

    Args:
        estado (str): Estado ao qual a ação será associada.
        acao (str): Nome da ação declarada para o estado.

    Raises:
        DeclaracaoWorkflowInvalidaError: Se algum parâmetro não for uma
            string não vazia.

    Returns:
        None: Esta função não retorna valor; apenas valida os parâmetros.
    """
    if not isinstance(estado, str) or not estado.strip():
        raise DeclaracaoWorkflowInvalidaError(
            "O parâmetro 'estado' deve ser uma string não vazia."
        )

    if not isinstance(acao, str) or not acao.strip():
        raise DeclaracaoWorkflowInvalidaError(
            "O parâmetro 'acao' deve ser uma string não vazia."
        )


def _criar_decorator(
    estado_declarado: str, acao_declarada: str
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Cria o decorator responsável por registrar e envolver o método.

    Mantém os valores declarados de estado e ação no escopo do decorator
    interno. Quando aplicado a um método, registra a função original no
    registro centralizado e cria um wrapper que processa a transição antes de
    executar o método.

    Args:
        estado_declarado (str): Estado associado ao método decorado.
        acao_declarada (str): Ação que será processada quando o método for
            chamado.

    Returns:
        Callable[[Callable[..., Any]], Callable[..., Any]]: Decorator que
            recebe o método da aplicação consumidora e devolve seu wrapper.
    """

    def decorator(metodo: Callable[..., Any]) -> Callable[..., Any]:
        """Registra o método e cria o wrapper responsável pela transição.

        O método original é armazenado no registro centralizado. O wrapper
        intercepta as chamadas, valida o estado recebido, solicita o
        processamento da transição ao runtime e executa a implementação
        original somente quando a transição é bem-sucedida.

        Args:
            metodo (Callable[..., Retorno]): Função ou método da aplicação
                consumidora associado ao estado e à ação declarados.

        Raises:
            DeclaracaoWorkflowInvalidaError: Se o objeto recebido não for
                chamável.
            AcaoDuplicadaError: Se outro método já estiver registrado para a
                mesma combinação de estado e ação.

        Returns:
            Callable[..., Any]: Wrapper que preserva os metadados do método
                original e controla o processamento da transição.
        """
        if not callable(metodo):
            raise DeclaracaoWorkflowInvalidaError(
                "O decorator @workflow deve ser aplicado a um método ou "
                "função."
            )

        registro_acoes.registrar(
            estado=estado_declarado,
            acao=acao_declarada,
            metodo=metodo,
        )

        if iscoroutinefunction(metodo):
            return _criar_wrapper_assincrono(
                metodo,
                estado_declarado,
                acao_declarada,
            )

        return _criar_wrapper_sincrono(
            metodo,
            estado_declarado,
            acao_declarada,
        )

    return decorator


def _criar_wrapper_sincrono(
    metodo: Callable[..., Any],
    estado_declarado: str,
    acao_declarada: str,
) -> Callable[..., Any]:
    """Cria o wrapper para executar métodos síncronos.

    Args:
        metodo (Callable[..., Any]): Método original decorado.
        estado_declarado (str): Estado associado ao método.
        acao_declarada (str): Ação associada ao método.

    Returns:
        Callable[..., Any]: Wrapper síncrono que processa a transição antes
            de executar o método original.
    """

    @wraps(metodo)
    def wrapper(
        *args: Any,
        estado: str,
        autor: str,
        **kwargs: Any,
    ) -> Any:
        """Processa a transição e executa o método síncrono original.

        Utiliza o estado e o autor recebidos na chamada para solicitar ao
        runtime o processamento da ação declarada em ``@workflow``. Quando o
        resultado indica sucesso, repassa os argumentos originais ao método e
        injeta o resultado da transição por meio de ``resultado_workflow``.

        O estado, o autor e a ação são utilizados pelo decorator e não são
        encaminhados ao método original. O argumento ``resultado_workflow``
        também é reservado e não pode ser informado pelo consumidor.

        Se o processamento retornar ``sucesso=False``, devolve esse resultado
        sem executar o método original. Exceções levantadas durante a
        validação ou o processamento da transição são propagadas ao chamador.

        Args:
            *args (Any): Argumentos posicionais destinados ao método original,
                incluindo ``self`` quando se tratar de um método de instância.
            estado (str): Estado atual da entidade. Deve ser igual ao estado
                declarado no decorator.
            autor (str): Identificação do responsável pela solicitação da
                transição, utilizada pelo motor do workflow.
            **kwargs (Any): Argumentos nomeados destinados ao método original.
                Não podem conter ``acao`` nem ``resultado_workflow``, pois
                esses parâmetros são controlados pelo decorator.

        Raises:
            EstadoWorkflowIncompativelError: Se o estado informado for
                diferente do estado associado ao método.
            TypeError: Se ``acao`` ou ``resultado_workflow`` forem informados
                manualmente entre os argumentos nomeados.
            RuntimeError: Se o runtime do workflow não estiver configurado.
            Exception: Propaga as exceções geradas pela validação ou pelo
                processamento da transição.

        Returns:
            Any: Valor retornado pelo método original quando a transição é
            concluída com sucesso. Se o resultado do processamento contiver
            ``sucesso=False``, retorna esse dicionário sem executar o método.
        """
        resultado = _processar_transicao(
            estado=estado,
            autor=autor,
            estado_declarado=estado_declarado,
            acao_declarada=acao_declarada,
            kwargs=kwargs,
        )
        if not resultado["sucesso"]:
            return resultado

        return metodo(*args, resultado_workflow=resultado, **kwargs)

    return wrapper


def _criar_wrapper_assincrono(
    metodo: Callable[..., Any],
    estado_declarado: str,
    acao_declarada: str,
) -> Callable[..., Any]:
    """Cria o wrapper para executar métodos assíncronos.

    O processamento da transição permanece síncrono. Após o sucesso, o método
    original é aguardado com ``await``, preservando seu comportamento
    assíncrono e seu valor de retorno.

    Args:
        metodo (Callable[..., Any]): Método assíncrono original decorado.
        estado_declarado (str): Estado associado ao método.
        acao_declarada (str): Ação associada ao método.

    Returns:
        Callable[..., Any]: Wrapper assíncrono que processa a transição antes
            de aguardar a execução do método original.
    """

    @wraps(metodo)
    async def wrapper(
        *args: Any,
        estado: str,
        autor: str,
        **kwargs: Any,
    ) -> Any:
        """Processa a transição e aguarda o método assíncrono original.

        Solicita ao runtime, de forma síncrona, o processamento da ação
        declarada em ``@workflow``, utilizando o estado atual e a identificação
        do autor recebidos na chamada. Somente depois de confirmar o sucesso
        da transição, aguarda a execução do método original com ``await``.

        O resultado do processamento é injetado no método original pelo
        argumento ``resultado_workflow``. Os argumentos ``estado`` e ``autor``
        são consumidos pelo wrapper, e a ação utilizada é sempre a declarada
        no decorator. Por isso, o consumidor não deve informar manualmente
        ``acao`` nem ``resultado_workflow``.

        Se o processamento retornar ``sucesso=False``, devolve o resultado
        sem iniciar a execução do método original. Qualquer exceção gerada
        durante a validação ou o processamento da transição é propagada, e o
        método assíncrono não é chamado. Exceções levantadas pelo próprio
        método original também são propagadas ao chamador quando o coroutine
        é aguardado.

        Args:
            *args (Any): Argumentos posicionais destinados ao método original,
                incluindo ``self`` quando se tratar de um método de instância.
            estado (str): Estado atual da entidade. Deve corresponder ao
                estado declarado no decorator.
            autor (str): Identificação do responsável pela solicitação da
                transição, utilizada pelo motor do workflow.
            **kwargs (Any): Argumentos nomeados destinados ao método original.
                Não podem conter ``acao`` nem ``resultado_workflow``, pois
                esses parâmetros são definidos ou injetados pelo decorator.

        Raises:
            EstadoWorkflowIncompativelError: Se o estado informado for
                diferente do estado associado ao método.
            TypeError: Se ``acao`` ou ``resultado_workflow`` forem informados
                manualmente entre os argumentos nomeados.
            RuntimeError: Se o runtime do workflow não estiver configurado.
            Exception: Propaga as exceções geradas pela validação, pelo
                processamento da transição ou pela execução do método original.

        Returns:
            Any: Corrotina que, quando aguardada, retorna o valor produzido
            pelo método original após o sucesso da transição. Se o resultado
            do processamento contiver ``sucesso=False``, retorna esse
            dicionário sem executar o método original.
        """
        resultado = _processar_transicao(
            estado=estado,
            autor=autor,
            estado_declarado=estado_declarado,
            acao_declarada=acao_declarada,
            kwargs=kwargs,
        )
        if not resultado["sucesso"]:
            return resultado

        return await metodo(*args, resultado_workflow=resultado, **kwargs)

    return wrapper


def _processar_transicao(
    *,
    estado: str,
    autor: str,
    estado_declarado: str,
    acao_declarada: str,
    kwargs: dict[str, Any],
) -> dict[str, Any]:
    """Valida a chamada e solicita o processamento da transição.

    Args:
        estado (str): Estado atual da entidade.
        autor (str): Identificação do responsável pela operação.
        estado_declarado (str): Estado associado ao método decorado.
        acao_declarada (str): Ação declarada no decorator.
        kwargs (dict[str, Any]): Argumentos nomeados enviados ao método.

    Returns:
        dict[str, Any]: Resultado retornado pelo motor após processar a
            transição com sucesso ou resultado defensivo com sucesso falso.

    Raises:
        EstadoWorkflowIncompativelError: Se o estado recebido não corresponder
            ao estado declarado.
        TypeError: Se argumentos reservados forem informados manualmente.
        RuntimeError: Se o runtime não estiver configurado.
    """
    _validar_chamada(estado, estado_declarado, acao_declarada, kwargs)
    return get_workflow().processar_transicao(
        estado=estado,
        acao=acao_declarada,
        autor=autor,
    )


def _validar_chamada(
    estado: str,
    estado_declarado: str,
    acao_declarada: str,
    kwargs: dict[str, Any],
) -> None:
    """Valida os argumentos da chamada ao método decorado.

    Confere se o estado atual informado pelo consumidor corresponde ao estado
    declarado em ``@workflow``. Também impede que o consumidor informe
    manualmente ``acao`` ou ``resultado_workflow``, pois esses valores são
    definidos e controlados pelo decorator.

    Args:
        estado (str): Estado atual da entidade no momento da chamada.
        estado_declarado (str): Estado associado ao método na declaração do
            decorator.
        acao_declarada (str): Ação associada ao método, utilizada na mensagem
            de erro quando os estados forem incompatíveis.
        kwargs (dict[str, Any]): Argumentos nomeados recebidos pelo wrapper e
            destinados ao método original.

    Raises:
        EstadoWorkflowIncompativelError: Se o estado atual for diferente do
            estado declarado no decorator.
        TypeError: Se ``acao`` ou ``resultado_workflow`` forem informados
            manualmente na chamada.

    Returns:
        None: Esta função não retorna valor; apenas valida os argumentos.
    """
    if estado != estado_declarado:
        raise EstadoWorkflowIncompativelError(
            f"A ação '{acao_declarada}' foi declarada para o estado "
            f"'{estado_declarado}', mas recebeu o estado '{estado}'."
        )

    if "acao" in kwargs:
        raise TypeError(
            "O parâmetro 'acao' é definido pelo decorator @workflow "
            "e não deve ser informado na chamada do método."
        )

    if "resultado_workflow" in kwargs:
        raise TypeError(
            "O parâmetro 'resultado_workflow' é definido pelo "
            "decorator @workflow e não deve ser informado na "
            "chamada do método."
        )
