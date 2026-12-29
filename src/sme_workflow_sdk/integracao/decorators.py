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
        transição e executa a implementação original em caso de sucesso.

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
    """_summary_.

    Args:
        metodo (Callable[..., Any]): _description_
        estado_declarado (str): _description_
        acao_declarada (str): _description_

    Returns:
        Callable[..., Any]: _description_
    """

    @wraps(metodo)
    def wrapper(
        *args: Any,
        estado: str,
        autor: str,
        **kwargs: Any,
    ) -> Any:
        """Processa a transição e executa o método em caso de sucesso.

        O estado recebido é comparado com o estado declarado no decorator.
        Em seguida, a transição é processada pelo runtime usando a ação
        declarada e o autor informado. Se houver sucesso, o resultado é
        injetado no método original pelo argumento ``resultado_workflow``.
        O estado e o autor não são repassados ao método original. Em caso
        de falha, o método original não é executado. No comportamento
        atual de ``MotorWorkflow``, falhas de validação ou processamento
        são sinalizadas por exceções, que são propagadas ao chamador.
        A verificação de ``sucesso=False`` é mantida como proteção para
        implementações que eventualmente retornem esse tipo de resultado.

        Args:
            *args (Any): Argumentos posicionais destinados ao método
                original.
            estado (str): Estado atual da entidade. Deve corresponder ao
                estado declarado no decorator.
            autor (str): Identificação do responsável pela operação. É
                utilizada no processamento da transição.
            **kwargs (Any): Argumentos nomeados destinados ao método
                original. Não devem conter ``acao`` nem
                ``resultado_workflow``, pois esses valores são definidos
                pelo decorator.

        Raises:
            EstadoWorkflowIncompativelError: Se o estado recebido for
                diferente do estado declarado no decorator.
            TypeError: Se ``acao`` ou ``resultado_workflow`` forem
                informados como argumentos da chamada.
            RuntimeError: Se o runtime não estiver configurado.

        Returns:
            Any: Valor retornado pelo método original após o
                processamento bem-sucedido da transição.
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
    """_summary_.

    Args:
        metodo (Callable[..., Any]): _description_
        estado_declarado (str): _description_
        acao_declarada (str): _description_

    Returns:
        Callable[..., Any]: _description_
    """

    @wraps(metodo)
    async def wrapper(
        *args: Any,
        estado: str,
        autor: str,
        **kwargs: Any,
    ) -> Any:
        """Processa a transição e executa o método em caso de sucesso.

        O estado recebido é comparado com o estado declarado no decorator.
        Em seguida, a transição é processada pelo runtime usando a ação
        declarada e o autor informado. Se houver sucesso, o resultado é
        injetado no método original pelo argumento ``resultado_workflow``.
        O estado e o autor não são repassados ao método original. Em caso
        de falha, o método original não é executado. No comportamento
        atual de ``MotorWorkflow``, falhas de validação ou processamento
        são sinalizadas por exceções, que são propagadas ao chamador.
        A verificação de ``sucesso=False`` é mantida como proteção para
        implementações que eventualmente retornem esse tipo de resultado.

        Args:
            *args (Any): Argumentos posicionais destinados ao método
                original.
            estado (str): Estado atual da entidade. Deve corresponder ao
                estado declarado no decorator.
            autor (str): Identificação do responsável pela operação. É
                utilizada no processamento da transição.
            **kwargs (Any): Argumentos nomeados destinados ao método
                original. Não devem conter ``acao`` nem
                ``resultado_workflow``, pois esses valores são definidos
                pelo decorator.

        Raises:
            EstadoWorkflowIncompativelError: Se o estado recebido for
                diferente do estado declarado no decorator.
            TypeError: Se ``acao`` ou ``resultado_workflow`` forem
                informados como argumentos da chamada.
            RuntimeError: Se o runtime não estiver configurado.

        Returns:
            Any: Valor retornado pelo método original após o
                processamento bem-sucedido da transição.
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
