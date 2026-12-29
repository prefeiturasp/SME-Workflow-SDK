import asyncio
from collections.abc import Callable
from inspect import unwrap
from pathlib import Path
from typing import Any, cast

import pytest

from sme_workflow_sdk.excecoes.configuracao import AcaoInvalidaError
from sme_workflow_sdk.excecoes.integracao import (
    AcaoDuplicadaError,
    DeclaracaoWorkflowInvalidaError,
    EstadoWorkflowIncompativelError,
)
from sme_workflow_sdk.integracao import registro_acoes, workflow
from sme_workflow_sdk.integracao.registro_acoes import RegistroAcoes
from sme_workflow_sdk.runtime import configure, shutdown


class TestRegistroAcoes:
    def test_decorator_registra_funcao_original(self) -> None:
        """O decorator registra e preserva a função original."""
        registro = RegistroAcoes()

        def executar_aprovacao(self: object) -> None:
            return None

        registro.registrar(
            estado="pendente", acao="aprovar", metodo=executar_aprovacao
        )

        assert (
            registro.obter(estado="pendente", acao="aprovar")
            is executar_aprovacao
        )

    def test_registro_permite_multiplas_acoes(self) -> None:
        """Permite registrar ações diferentes para o mesmo estado."""
        registro = RegistroAcoes()

        def aprovar() -> str:
            return "aprovado"

        def reprovar() -> str:
            return "reprovado"

        registro.registrar(
            estado="pendente",
            acao="aprovar",
            metodo=aprovar,
        )
        registro.registrar(
            estado="pendente",
            acao="reprovar",
            metodo=reprovar,
        )

        assert (
            registro.obter(
                estado="pendente",
                acao="aprovar",
            )
            is aprovar
        )

        assert (
            registro.obter(
                estado="pendente",
                acao="reprovar",
            )
            is reprovar
        )

    def test_registro_permite_mesma_acao_em_estados_diferentes(self) -> None:
        """A mesma ação pode ser registrada em estados distintos."""
        registro = RegistroAcoes()

        def unidade_executar_aprovacao() -> None:
            return None

        def diretoria_executa_aprovacao() -> None:
            return None

        def administrador_executa_aprovacao() -> None:
            return None

        registro.registrar(
            estado="pendente_unidade",
            acao="aprovar",
            metodo=unidade_executar_aprovacao,
        )
        registro.registrar(
            estado="pendente_diretoria",
            acao="aprovar",
            metodo=diretoria_executa_aprovacao,
        )
        registro.registrar(
            estado="pendente_administrador",
            acao="aprovar",
            metodo=administrador_executa_aprovacao,
        )

        assert (
            registro.obter(estado="pendente_unidade", acao="aprovar")
            is unidade_executar_aprovacao
        )
        assert (
            registro.obter(estado="pendente_diretoria", acao="aprovar")
            is diretoria_executa_aprovacao
        )
        assert (
            registro.obter(estado="pendente_administrador", acao="aprovar")
            is administrador_executa_aprovacao
        )

    def test_registro_rejeita_combinacao_duplicada(self) -> None:
        """Métodos diferentes não podem compartilhar estado e ação."""
        registro = RegistroAcoes()

        def unidade_executar_aprovacao() -> None:
            return None

        def diretoria_executa_aprovacao() -> None:
            return None

        registro.registrar(
            estado="pendente",
            acao="aprovar",
            metodo=unidade_executar_aprovacao,
        )

        with pytest.raises(AcaoDuplicadaError) as exc:
            registro.registrar(
                estado="pendente",
                acao="aprovar",
                metodo=diretoria_executa_aprovacao,
            )
        assert (
            str(exc.value)
            == "Já existe um método registrado para o estado 'pendente' e a "
            "ação 'aprovar': unidade_executar_aprovacao."
        )

    def test_registro_idempotente_para_mesma_funcao(self) -> None:
        """Registrar novamente a mesma função não gera duplicidade."""
        registro = RegistroAcoes()

        def aprovar() -> None:
            return None

        def reprovar() -> None:
            return None

        registro.registrar(estado="pendente", acao="aprovar", metodo=aprovar)
        registro.registrar(estado="pendente", acao="aprovar", metodo=aprovar)
        registro.registrar(estado="pendente", acao="aprovar", metodo=aprovar)

        registro.registrar(estado="pendente", acao="reprovar", metodo=reprovar)
        registro.registrar(estado="pendente", acao="reprovar", metodo=reprovar)
        registro.registrar(estado="pendente", acao="reprovar", metodo=reprovar)

        metodos = registro.listar()
        assert len(metodos) == 2
        assert ("pendente", "aprovar") in metodos
        assert ("pendente", "reprovar") in metodos

    def test_limpar_remove_todos_os_registros(self) -> None:
        """O método limpar remove todas as ações registradas."""
        registro = RegistroAcoes()

        def aprovar() -> None:
            return None

        def reprovar() -> None:
            return None

        registro.registrar(
            estado="pendente",
            acao="aprovar",
            metodo=aprovar,
        )
        registro.registrar(
            estado="pendente",
            acao="reprovar",
            metodo=reprovar,
        )

        registro.limpar()

        assert registro.listar() == {}
        assert (
            registro.obter(
                estado="pendente",
                acao="aprovar",
            )
            is None
        )

    def test_listar_retorna_copia_dos_registros(self) -> None:
        """Alterações na cópia não modificam o registro original."""
        registro = RegistroAcoes()

        def aprovar() -> None:
            return None

        registro.registrar(
            estado="pendente",
            acao="aprovar",
            metodo=aprovar,
        )

        registros = registro.listar()
        registros.clear()

        assert (
            registro.obter(
                estado="pendente",
                acao="aprovar",
            )
            is aprovar
        )


class TestDecorators:
    @pytest.mark.parametrize("parametro", ["estado", "acao"])
    @pytest.mark.parametrize("valor", ["", "   ", None, 123])
    def test_decorator_rejeita_parametro_invalido(
        self, parametro: str, valor: Any
    ) -> None:
        """O decorator exige estado e ação como strings não vazias."""
        argumentos = {"estado": "pendente", "acao": "aprovar"}
        argumentos[parametro] = valor

        with pytest.raises(DeclaracaoWorkflowInvalidaError) as exc:
            workflow(**argumentos)

        assert (
            str(exc.value)
            == f"O parâmetro '{parametro}' deve ser uma string não vazia."
        )

    def test_decorator_registra_metodo_na_importacao(self) -> None:
        """A declaração registra apenas os métodos decorados com workflow."""

        class Servico:
            @workflow(estado="pendente", acao="aprovar")
            def aprovar(self) -> None:
                return None

            @workflow(estado="pendente", acao="reprovar")
            def reprovar(self) -> None:
                return None

            def obter_dados(self) -> str:
                return "dados"

        assert registro_acoes.obter(
            estado="pendente", acao="aprovar"
        ) is unwrap(Servico.aprovar)

        assert registro_acoes.obter(
            estado="pendente", acao="reprovar"
        ) is unwrap(Servico.reprovar)

        assert (
            registro_acoes.obter(
                estado="pendente",
                acao="obter_dados",
            )
            is None
        )

    def test_decorator_rejeita_objeto_nao_chamavel(self) -> None:
        """O decorator rejeita objetos que não são métodos ou funções."""

        objeto_invalido = cast(Callable[..., Any], object())

        with pytest.raises(DeclaracaoWorkflowInvalidaError) as exc:
            workflow(estado="pendente", acao="aprovar")(objeto_invalido)
        assert (
            str(exc.value)
            == "O decorator @workflow deve ser aplicado a um método ou função."
        )

    def test_decorator_utiliza_acao_declarada_e_injeta_resultado(
        self, yaml_valido: Path
    ) -> None:
        """Utiliza a ação declarada e injeta o resultado da transição."""
        configure(yaml_valido)

        class Servico:
            @workflow(estado="aberto", acao="aprovar")
            def aprovar(
                self, *, resultado_workflow: dict[str, Any], valor: int
            ) -> tuple[str, int]:
                return resultado_workflow["proximo_estado"], valor

        resultado = Servico().aprovar(
            estado="aberto",
            autor="usuario_1",
            valor=10,
        )

        assert resultado == ("aprovado", 10)

    def test_decorator_nao_permite_informar_acao_manualmente(self) -> None:
        """A aplicação não pode sobrescrever a ação declarada no decorator."""

        class Servico:
            @workflow(estado="pendente", acao="aprovar")
            def aprovar(self, *, acao: str) -> str:
                return acao

        with pytest.raises(
            TypeError, match="parâmetro.*definido pelo decorator"
        ):
            Servico().aprovar(
                estado="pendente",
                autor="usuario_1",
                acao="rejeitar",
            )

    def test_decorator_nao_permite_informar_resultado_manualmente(
        self,
    ) -> None:
        """O resultado da transição deve ser injetado pelo decorator."""

        class Servico:
            @workflow(estado="pendente_resultado_manual", acao="aprovar")
            def aprovar(
                self, *, resultado_workflow: dict[str, Any]
            ) -> dict[str, Any]:
                return resultado_workflow

        with pytest.raises(TypeError) as exc:
            Servico().aprovar(
                estado="pendente_resultado_manual",
                autor="usuario_1",
                resultado_workflow={"sucesso": True},
            )
        assert (
            str(exc.value)
            == "O parâmetro 'resultado_workflow' é definido pelo decorator "
            "@workflow e não deve ser informado na chamada do método."
        )

    def test_decorator_retorna_resultado_quando_transicao_nao_tem_sucesso(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Não executa o método quando o motor retorna sucesso falso."""
        resultado_transicao = {
            "sucesso": False,
            "mensagem": "Transição negada.",
        }
        chamadas: list[bool] = []

        class MotorFake:
            def processar_transicao(
                self, *, estado: str, acao: str, autor: str
            ) -> dict[str, Any]:
                assert estado == "pendente_resultado_falso"
                assert acao == "aprovar"
                assert autor == "usuario_1"
                return resultado_transicao

        monkeypatch.setattr(
            "sme_workflow_sdk.integracao.decorators.get_workflow",
            lambda: MotorFake(),
        )

        class Servico:
            @workflow(estado="pendente_resultado_falso", acao="aprovar")
            def aprovar(self, *, resultado_workflow: dict[str, Any]) -> None:
                chamadas.append(True)

        resultado = Servico().aprovar(
            estado="pendente_resultado_falso",
            autor="usuario_1",
        )

        assert resultado is resultado_transicao
        assert chamadas == []

    @pytest.mark.parametrize(
        ("estado", "acao"),
        [
            ("", "aprovar"),
            ("   ", "aprovar"),
            (None, "aprovar"),
            (123, "aprovar"),
            ("pendente", ""),
            ("pendente", "   "),
            ("pendente", None),
            ("pendente", 123),
        ],
    )
    def test_decorator_rejeita_estado_ou_acao_invalido(
        self,
        estado: object,
        acao: object,
    ) -> None:
        """O decorator exige estado e ação como strings não vazias."""
        workflow_generico = cast(
            Callable[..., object],
            workflow,
        )

        with pytest.raises(DeclaracaoWorkflowInvalidaError) as exc:
            workflow_generico(
                estado=estado,
                acao=acao,
            )
        assert "deve ser uma string não vazia." in str(exc.value)

    def test_decorator_rejeita_estado_diferente_do_declarado(
        self,
        yaml_valido: Path,
    ) -> None:
        """Rejeita estado diferente daquele declarado no decorator."""
        configure(yaml_valido)
        chamadas: list[int] = []

        class Servico:
            @workflow(estado="aberto", acao="aprovar")
            def aprovar(
                self, *, resultado_workflow: dict[str, Any], valor: int
            ) -> int:
                chamadas.append(valor)
                return valor * 2

        with pytest.raises(EstadoWorkflowIncompativelError) as exc:
            Servico().aprovar(estado="aprovado", autor="usuario_1", valor=10)

        assert (
            str(exc.value)
            == "A ação 'aprovar' foi declarada para o estado 'aberto', mas "
            "recebeu o estado 'aprovado'."
        )
        assert chamadas == []

    def test_decorator_exige_estado_na_chamada(
        self,
        yaml_valido: Path,
    ) -> None:
        """Exige o parâmetro estado ao chamar um método decorado."""
        configure(yaml_valido)

        class Servico:
            @workflow(estado="aberto", acao="aprovar")
            def aprovar(self, *, acao: str, valor: int) -> int:
                return valor * 2

        with pytest.raises(TypeError) as exc:
            Servico().aprovar(autor="usuario_1", valor=10)

        assert "missing 1 required keyword-only argument: 'estado'" in str(
            exc.value
        )

    def test_decorator_exige_runtime_configurado(self) -> None:
        """Propaga erro quando o método é chamado sem runtime configurado."""

        shutdown()

        class Servico:
            @workflow(estado="aberto", acao="aprovar")
            def aprovar(
                self, *, resultado_workflow: dict[str, Any], valor: int
            ) -> int:
                return valor * 2

        with pytest.raises(
            RuntimeError,
            match="O runtime do workflow ainda não foi inicializado.",
        ):
            Servico().aprovar(
                estado="aberto",
                autor="usuario_1",
                valor=10,
            )

    def test_decorator_rejeita_metodos_com_mesma_combinacao(self) -> None:
        """Não permite métodos diferentes para a mesma combinação."""

        class Servico:
            @workflow(estado="pendente", acao="aprovar")
            def aprovar(self) -> None:
                return None

        with pytest.raises(AcaoDuplicadaError) as exc:

            class OutroServico:
                @workflow(estado="pendente", acao="aprovar")
                def aprovar(self) -> None:
                    return None

        assert (
            str(exc.value)
            == "Já existe um método registrado para o estado 'pendente' e a "
            "ação 'aprovar': aprovar."
        )

    def test_decorator_executa_metodo_assincrono_e_injeta_resultado(
        self, yaml_valido: Path
    ) -> None:
        """Processa a transição e aguarda o método assíncrono."""
        configure(yaml_valido)

        class Servico:
            @workflow(estado="aprovado", acao="iniciar_execucao")
            async def iniciar_execucao(
                self, *, resultado_workflow: dict[str, Any], valor: int
            ) -> tuple[str, int]:
                await asyncio.sleep(0)
                return resultado_workflow["proximo_estado"], valor

        resultado = asyncio.run(
            Servico().iniciar_execucao(
                estado="aprovado",
                autor="usuario_1",
                valor=10,
            )
        )

        assert resultado == ("em_execucao", 10)

    def test_decorator_metodo_assincrono_nao_executa_se_transicao_falhar(
        self, yaml_valido: Path
    ) -> None:
        """Propaga a falha da transição sem executar o método assíncrono."""
        configure(yaml_valido)
        chamadas: list[bool] = []

        class Servico:
            @workflow(estado="em_execucao", acao="aprovar")
            async def aprovar(
                self, *, resultado_workflow: dict[str, Any]
            ) -> None:
                chamadas.append(True)

        with pytest.raises(AcaoInvalidaError) as exc:
            asyncio.run(
                Servico().aprovar(
                    estado="em_execucao",
                    autor="usuario_1",
                )
            )

        assert chamadas == []
        assert (
            str(exc.value)
            == "A ação 'aprovar' não é permitida no estado 'em_execucao'."
        )

    def test_decorator_metodo_assincrono_retorna_resultado_sem_sucesso(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Não executa o método assíncrono quando o resultado falha."""
        resultado_transicao = {"sucesso": False, "mensagem": "Negada."}
        chamadas: list[bool] = []

        class MotorFake:
            def processar_transicao(
                self, *, estado: str, acao: str, autor: str
            ) -> dict[str, Any]:
                return resultado_transicao

        monkeypatch.setattr(
            "sme_workflow_sdk.integracao.decorators.get_workflow",
            lambda: MotorFake(),
        )

        class Servico:
            @workflow(estado="aberto", acao="aprovar")
            async def aprovar(
                self, *, resultado_workflow: dict[str, Any]
            ) -> None:
                chamadas.append(True)

        resultado = asyncio.run(
            Servico().aprovar(
                estado="aberto",
                autor="usuario_1",
            )
        )

        assert resultado is resultado_transicao
        assert chamadas == []
