# TRACE: 008-alta-coesao-baixo-acoplamento | Testes de isolamento multi-tenant do Harness Base PME. | sha256:f673c21d
"""Testes de isolamento multi-tenant do Harness Base PME."""

import pytest
from django.contrib.auth import get_user_model

from multi_tenant.models import (
    ApprovalRecord,
    Department,
    Employee,
    ExecutionAuditRecord,
    ExecutionRequest,
    GovernanceLevel,
    MachineInstance,
    PolicyRule,
    ResourceScope,
    Tenant,
)
from multi_tenant.services import AccessPolicyService, ExecutionBroker

User = get_user_model()


@pytest.mark.django_db
def test_cross_tenant_nao_vaza_por_manager():
    """O manager de escopo deve isolar consultas entre tenants."""
    tenant_a = Tenant.objects.create(name="Empresa A")
    tenant_b = Tenant.objects.create(name="Empresa B")

    Department.objects.create(tenant=tenant_a, name="Financeiro A")
    Department.objects.create(tenant=tenant_b, name="Financeiro B")

    # Todo tenant nasce com o departamento "Geral" (auto-install de presets
    # MCP). O isolamento se prova sobre o que cada tenant criou.
    deps_a = list(Department.objects.tenant(tenant_a.id).exclude(name="Geral"))
    deps_b = list(Department.objects.tenant(tenant_b.id).exclude(name="Geral"))

    assert len(deps_a) == 1
    assert len(deps_b) == 1
    assert deps_a[0].tenant_id == tenant_a.id
    assert deps_b[0].tenant_id == tenant_b.id


@pytest.mark.django_db
def test_tenant_scoped_manager_nao_filtra_automaticamente():
    """Comportamento explícito: all() não escopa; unscoped() é o escape deliberado."""
    tenant_a = Tenant.objects.create(name="Escopo A")
    tenant_b = Tenant.objects.create(name="Escopo B")
    Department.objects.create(tenant=tenant_a, name="Dep A")
    Department.objects.create(tenant=tenant_b, name="Dep B")

    # `all()` não escopa; `unscoped()` é o escape explícito; `tenant()` filtra.
    # Cada tenant ganha também o departamento "Geral" automático.
    total = Department.objects.count()
    assert total == Department.objects.unscoped().count()
    assert total >= 2
    assert Department.objects.tenant(tenant_a.id).exclude(name="Geral").count() == 1

    # `department()` é o filtro tenant+departamento: só vale para modelo que tem
    # as DUAS FKs (Department não tem `department_id`; Employee não tem
    # `tenant_id`). ExecutionRequest tem as duas.
    dep_a = Department.objects.tenant(tenant_a.id).first()
    dep_b = Department.objects.tenant(tenant_b.id).first()
    user_a = get_user_model().objects.create_user(username="escopo_a")
    user_b = get_user_model().objects.create_user(username="escopo_b")
    emp_a = Employee.objects.create(user=user_a, department=dep_a)
    emp_b = Employee.objects.create(user=user_b, department=dep_b)
    escopo = ResourceScope.objects.create(
        tenant=tenant_a, name="Escopo", scope_type="local", resource_id="recurso-escopo"
    )
    maquina = MachineInstance.objects.create(tenant=tenant_a, user=user_a, instance_key="maq-a")
    ExecutionRequest.objects.create(
        tenant=tenant_a, user=user_a, department=dep_a, machine=maquina, resource_scope=escopo
    )
    ExecutionRequest.objects.create(
        tenant=tenant_b,
        user=user_b,
        department=dep_b,
        machine=MachineInstance.objects.create(tenant=tenant_b, user=user_b, instance_key="maq-b"),
        resource_scope=ResourceScope.objects.create(
            tenant=tenant_b, name="Escopo B", scope_type="local", resource_id="recurso-b"
        ),
    )
    assert emp_a.department_id == dep_a.id and emp_b.department_id == dep_b.id

    assert ExecutionRequest.objects.department(tenant_a.id, dep_a.id).count() == 1
    assert ExecutionRequest.objects.department(tenant_a.id, dep_b.id).count() == 0
    assert ExecutionRequest.objects.department(tenant_b.id, dep_b.id).count() == 1


@pytest.mark.django_db
def test_matriz_papeis_executavel():
    """T115: matriz de papéis distinguente admin_pme, admin_matriz, supervisor e funcionário."""
    from multi_tenant.papeis import (
        Capacidade,
        Papel,
        departments_no_escopo,
        papel_do,
        pode,
    )

    tenant = Tenant.objects.create(name="PME T115")
    matriz = Department.objects.create(tenant=tenant, name="Matriz", kind=Department.KIND_MATRIZ)
    filial = Department.objects.create(
        tenant=tenant,
        name="Filial SP",
        kind=Department.KIND_FILIAL,
        matriz=matriz,
    )
    depto_outro = Department.objects.create(tenant=tenant, name="RH")

    user_pme = User.objects.create_user(username="owner", password="x")
    emp_pme = Employee.objects.create(
        user=user_pme, department=matriz, is_tenant_admin=True, is_department_admin=True
    )
    user_matriz = User.objects.create_user(username="adm_matriz", password="x")
    emp_matriz = Employee.objects.create(
        user=user_matriz, department=matriz, is_department_admin=True
    )
    user_filial = User.objects.create_user(username="sup_filial", password="x")
    emp_filial = Employee.objects.create(
        user=user_filial, department=filial, is_department_admin=True
    )
    user_func = User.objects.create_user(username="func", password="x")
    emp_func = Employee.objects.create(user=user_func, department=filial)

    assert papel_do(emp_pme) == Papel.ADMIN_PME
    assert papel_do(emp_matriz) == Papel.ADMIN_MATRIZ
    assert papel_do(emp_filial) == Papel.SUPERVISOR_FILIAL
    assert papel_do(emp_func) == Papel.FUNCIONARIO

    assert pode(emp_pme, Capacidade.GERENCIAR_DEPARTAMENTOS) is True
    assert pode(emp_pme, Capacidade.VER_TODOS_DEPARTAMENTOS) is True
    assert pode(emp_matriz, Capacidade.GERENCIAR_AGENTES_FILIAIS) is True
    assert pode(emp_matriz, Capacidade.VER_TODOS_DEPARTAMENTOS) is False
    assert pode(emp_matriz, Capacidade.GERENCIAR_BILLING) is False
    assert pode(emp_filial, Capacidade.CRIAR_AGENTES) is True
    assert pode(emp_filial, Capacidade.GERENCIAR_AGENTES_FILIAIS) is False
    assert pode(emp_func, Capacidade.CHAT) is True
    assert pode(emp_func, Capacidade.CRIAR_AGENTES) is False

    # "Geral" nasce com o tenant (auto-install de presets MCP): comparar só os
    # departamentos que o cenário criou.
    def _sem_geral(depts):
        return {d.pk for d in depts if d.name != "Geral"}

    escopo_pme = _sem_geral(departments_no_escopo(emp_pme))
    assert escopo_pme == {matriz.pk, filial.pk, depto_outro.pk}

    escopo_matriz = _sem_geral(departments_no_escopo(emp_matriz))
    assert escopo_matriz == {matriz.pk, filial.pk}

    escopo_filial = _sem_geral(departments_no_escopo(emp_filial))
    assert escopo_filial == {filial.pk}


@pytest.mark.django_db
def test_department_kind_matriz_check_constraint():
    """Filial exige matriz; matriz/departamento não podem ter matriz vinculada."""
    from django.db import IntegrityError, transaction

    tenant = Tenant.objects.create(name="PME constraint")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            Department.objects.create(
                tenant=tenant, name="Filial órfã", kind=Department.KIND_FILIAL, matriz=None
            )


@pytest.mark.django_db
def test_execution_broker_vincula_request_a_sessao_do_agente():
    """T120: pedido de execução pendente referencia a AgentSession correta."""
    from agente_runtime.models import AgentSession, AgentTemplate

    tenant = Tenant.objects.create(name="Empresa Sessao T120")
    dept = Department.objects.create(tenant=tenant, name="Financeiro")
    user = User.objects.create_user(username="dono_sessao", password="secret")
    emp = Employee.objects.create(user=user, department=dept)
    template = AgentTemplate.objects.create(department=dept, name="Agente T120")
    sessao = AgentSession.objects.create(agent_template=template, employee=emp)
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-sessao-t120",
        name="PC Sessao",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Arquivo sessao",
        scope_type="local",
        resource_id="local-sessao-t120",
        path="/srv/empresa/sessao",
        allowed_departments=["Financeiro"],
        allowed_actions=["write"],
        allow_read=True,
        allow_write=True,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept,
        machine=machine,
        action="write",
        decision="require_approval",
        risk_level="high",
    )

    result = ExecutionBroker().dispatch(
        tenant=tenant,
        user=user,
        department=dept,
        machine=machine,
        action="write",
        resource_scope=scope,
        payload={"content": "novo"},
        session=sessao,
    )

    assert result["status"] == "pending_approval"
    assert result["session_id"] == str(sessao.id)
    pedido = ExecutionRequest.objects.get(pk=result["request_id"])
    assert pedido.session_id == sessao.id

    fila = ExecutionBroker().list_pending_requests(tenant=tenant, department=dept)
    assert any(item["session_id"] == str(sessao.id) for item in fila)


@pytest.mark.django_db
def test_execution_broker_resolve_sessao_via_payload_session_id():
    """T120: session_id no payload também vincula o pedido à sessão."""
    from agente_runtime.models import AgentSession, AgentTemplate

    tenant = Tenant.objects.create(name="Empresa Payload T120")
    dept = Department.objects.create(tenant=tenant, name="Ops")
    user = User.objects.create_user(username="dono_payload", password="secret")
    emp = Employee.objects.create(user=user, department=dept)
    template = AgentTemplate.objects.create(department=dept, name="Agente Payload")
    sessao = AgentSession.objects.create(agent_template=template, employee=emp)
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-payload-t120",
        name="PC Payload",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Escopo payload",
        scope_type="local",
        resource_id="local-payload-t120",
        path="/srv/empresa/payload",
        allowed_departments=["Ops"],
        allowed_actions=["write"],
        allow_read=True,
        allow_write=True,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept,
        machine=machine,
        action="write",
        decision="require_approval",
        risk_level="high",
    )

    result = ExecutionBroker().dispatch(
        tenant=tenant,
        user=user,
        department=dept,
        machine=machine,
        action="write",
        resource_scope=scope,
        payload={"session_id": str(sessao.id), "content": "novo"},
    )

    pedido = ExecutionRequest.objects.get(pk=result["request_id"])
    assert pedido.session_id == sessao.id
    assert result["session_id"] == str(sessao.id)


@pytest.mark.django_db
def test_cross_department_filtra_corretamente():
    """A consulta por departamento deve ser restrita ao tenant dono."""
    tenant = Tenant.objects.create(name="Empresa A")
    dep_fin = Department.objects.create(tenant=tenant, name="Financeiro")
    dep_ops = Department.objects.create(tenant=tenant, name="Operações")

    financeiros = list(Department.objects.tenant(tenant.id).filter(pk=dep_fin.id))
    operacoes = list(Department.objects.tenant(tenant.id).filter(pk=dep_ops.id))

    assert [d.name for d in financeiros] == ["Financeiro"]
    assert [d.name for d in operacoes] == ["Operações"]


@pytest.mark.django_db
def test_tenant_suspenso_nao_inicia_sessao():
    """Tenant com status diferente de ACTIVE não pode operar agentes."""
    tenant = Tenant.objects.create(name="Empresa Inadimplente", active_plan_status="PAST_DUE")

    assert tenant.is_active() is False
    assert tenant.active_plan_status == "PAST_DUE"


@pytest.mark.django_db
def test_policy_allows_only_authorized_scope_for_department():
    """Acesso deve ser permitido apenas se o diretório e o departamento estiverem autorizados."""
    tenant = Tenant.objects.create(name="Empresa Financeira")
    dept_fin = Department.objects.create(tenant=tenant, name="Financeiro")
    user = User.objects.create_user(username="analista", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-fin-01",
        name="PC Financeiro",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Financeiro compartilhado",
        scope_type="network_share",
        resource_id="share-financeiro-01",
        path="\\\\servidor\\financeiro",
        allowed_departments=["Financeiro"],
        allowed_actions=["read"],
        allow_read=True,
        allow_write=False,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept_fin,
        machine=machine,
        action="read",
        decision="allow",
        risk_level="low",
    )

    decision = AccessPolicyService().evaluate(
        tenant=tenant,
        user=user,
        department=dept_fin,
        machine=machine,
        action="read",
        resource_scope=scope,
    )

    assert decision["decision"] == "allow"
    assert decision["require_approval"] is False


@pytest.mark.django_db
def test_policy_denies_cross_department_access_to_shared_folder():
    """Um departamento não pode ler recursos reservados a outro setor sem autorização explícita."""
    tenant = Tenant.objects.create(name="Empresa Multi Setor")
    dept_fin = Department.objects.create(tenant=tenant, name="Financeiro")
    dept_rh = Department.objects.create(tenant=tenant, name="RH")
    user = User.objects.create_user(username="rh_user", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-rh-01",
        name="PC RH",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Financeiro compartilhado",
        scope_type="network_share",
        resource_id="share-financeiro-01",
        path="\\\\servidor\\financeiro",
        allowed_departments=["Financeiro"],
        allowed_actions=["read"],
        allow_read=True,
        allow_write=False,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept_fin,
        machine=machine,
        action="read",
        decision="allow",
        risk_level="low",
    )

    decision = AccessPolicyService().evaluate(
        tenant=tenant,
        user=user,
        department=dept_rh,
        machine=machine,
        action="read",
        resource_scope=scope,
    )

    assert decision["decision"] == "deny"
    assert decision["require_approval"] is False
    assert "Financeiro" in decision["reason"] or "autorizado" in decision["reason"].lower()


@pytest.mark.django_db
def test_policy_requires_approval_for_high_risk_write_in_scope():
    """Ações de alto risco devem exigir aprovação humana mesmo quando o recurso é válido."""
    tenant = Tenant.objects.create(name="Empresa Alto Risco")
    dept_fin = Department.objects.create(tenant=tenant, name="Financeiro")
    user = User.objects.create_user(username="contador", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-cont-01",
        name="PC Contabilidade",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Contas a pagar",
        scope_type="local",
        resource_id="local-financeiro-01",
        path="/srv/empresa/financeiro",
        allowed_departments=["Financeiro"],
        allowed_actions=["write"],
        allow_read=True,
        allow_write=True,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept_fin,
        machine=machine,
        action="write",
        decision="require_approval",
        risk_level="high",
    )

    decision = AccessPolicyService().evaluate(
        tenant=tenant,
        user=user,
        department=dept_fin,
        machine=machine,
        action="write",
        resource_scope=scope,
    )

    assert decision["decision"] == "require_approval"
    assert decision["require_approval"] is True
    assert decision["risk_level"] == "high"


@pytest.mark.django_db
def test_policy_denies_write_on_shared_or_cloud_scope_when_write_disabled():
    """Escopos compartilhados ou em nuvem devem respeitar a flag explícita de escrita."""
    tenant = Tenant.objects.create(name="Empresa Compartilhada")
    dept_fin = Department.objects.create(tenant=tenant, name="Financeiro")
    user = User.objects.create_user(username="share_user", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-share-01",
        name="PC Compartilhado",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Drive compartilhado",
        scope_type="cloud",
        resource_id="cloud-drive-01",
        path="https://cloud.example.com/shared",
        allowed_departments=["Financeiro"],
        allowed_actions=["read", "write"],
        allow_read=True,
        allow_write=False,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept_fin,
        machine=machine,
        action="write",
        decision="allow",
        risk_level="medium",
    )

    decision = AccessPolicyService().evaluate(
        tenant=tenant,
        user=user,
        department=dept_fin,
        machine=machine,
        action="write",
        resource_scope=scope,
    )

    assert decision["decision"] == "deny"
    assert decision["require_approval"] is False
    assert decision["risk_level"] in {"high", "critical"}
    assert "escrita" in decision["reason"].lower()


@pytest.mark.django_db
def test_execution_broker_builds_approved_local_request():
    """Execução local deve criar um pedido aprovado quando a política e o escopo forem válidos."""
    tenant = Tenant.objects.create(name="Empresa Local")
    dept_fin = Department.objects.create(tenant=tenant, name="Financeiro")
    user = User.objects.create_user(username="local_user", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-local-01",
        name="PC Local",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Pasta local financeira",
        scope_type="local",
        resource_id="local-fin-01",
        path="/srv/empresa/financeiro",
        allowed_departments=["Financeiro"],
        allowed_actions=["read"],
        allow_read=True,
        allow_write=False,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept_fin,
        machine=machine,
        action="read",
        decision="allow",
        risk_level="low",
    )

    result = ExecutionBroker().dispatch(
        tenant=tenant,
        user=user,
        department=dept_fin,
        machine=machine,
        action="read",
        resource_scope=scope,
        payload={"path": "/srv/empresa/financeiro/relatorio.txt"},
    )

    assert result["status"] == "approved"
    assert result["request_id"] is not None
    assert ExecutionRequest.objects.filter(pk=result["request_id"]).exists()
    assert ExecutionAuditRecord.objects.filter(execution_request_id=result["request_id"]).exists()


@pytest.mark.django_db
def test_execution_broker_requires_approval_for_high_risk_write():
    """Execução de risco alto deve ficar pendente de aprovação e não executar automaticamente."""
    tenant = Tenant.objects.create(name="Empresa Aprovação")
    dept_fin = Department.objects.create(tenant=tenant, name="Financeiro")
    user = User.objects.create_user(username="aprovador", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-aprovacao-01",
        name="PC Aprovação",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Arquivo financeiro crítico",
        scope_type="local",
        resource_id="local-fin-critico",
        path="/srv/empresa/financeiro/critico",
        allowed_departments=["Financeiro"],
        allowed_actions=["write"],
        allow_read=True,
        allow_write=True,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept_fin,
        machine=machine,
        action="write",
        decision="require_approval",
        risk_level="high",
    )

    result = ExecutionBroker().dispatch(
        tenant=tenant,
        user=user,
        department=dept_fin,
        machine=machine,
        action="write",
        resource_scope=scope,
        payload={"path": "/srv/empresa/financeiro/critico/arquivo.txt", "content": "novo"},
    )

    assert result["status"] == "pending_approval"
    assert result["approval_required"] is True
    assert ExecutionRequest.objects.filter(pk=result["request_id"]).exists()


@pytest.mark.django_db
def test_execution_broker_completes_approved_request_after_human_decision():
    """Uma aprovação humana deve fechar o pedido e registrar a decisão para auditoria."""
    tenant = Tenant.objects.create(name="Empresa Aprovacao Final")
    dept_fin = Department.objects.create(tenant=tenant, name="Financeiro")
    approver = User.objects.create_user(username="aprovador_final", password="secret")
    governance = GovernanceLevel.objects.create(
        tenant=tenant,
        name="Supervisor Final",
        pode_executar_rotinas=True,
    )
    Employee.objects.create(user=approver, department=dept_fin, governance_level=governance)
    user = User.objects.create_user(username="usuario_local", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-final-01",
        name="PC Final",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Arquivo financeiro crítico",
        scope_type="local",
        resource_id="local-fin-critico-final",
        path="/srv/empresa/financeiro/critico",
        allowed_departments=["Financeiro"],
        allowed_actions=["write"],
        allow_read=True,
        allow_write=True,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept_fin,
        machine=machine,
        action="write",
        decision="require_approval",
        risk_level="high",
    )

    pending = ExecutionBroker().dispatch(
        tenant=tenant,
        user=user,
        department=dept_fin,
        machine=machine,
        action="write",
        resource_scope=scope,
        payload={"path": "/srv/empresa/financeiro/critico/arquivo.txt", "content": "novo"},
    )

    result = ExecutionBroker().approve_request(
        execution_request_id=pending["request_id"],
        approver=approver,
        approved=True,
        reason="Aprovação de operação sensível conferida.",
    )

    request = ExecutionRequest.objects.get(pk=pending["request_id"])
    assert result["status"] == "approved"
    assert request.status == "approved"
    assert ApprovalRecord.objects.filter(
        execution_request=request,
        approver=approver,
        approved=True,
    ).exists()
    assert ExecutionAuditRecord.objects.filter(
        execution_request=request,
        outcome="approved",
    ).exists()


@pytest.mark.django_db
def test_execution_broker_aprovacao_idempotente_sem_duplicar_auditoria():
    """T125: reenvio de aprovação não duplica ApprovalRecord nem ExecutionAuditRecord."""
    tenant = Tenant.objects.create(name="Empresa Idem Aprov")
    dept = Department.objects.create(tenant=tenant, name="Financeiro")
    approver = User.objects.create_user(username="aprov_idem", password="secret")
    governance = GovernanceLevel.objects.create(
        tenant=tenant,
        name="Sup Idem",
        pode_executar_rotinas=True,
    )
    Employee.objects.create(user=approver, department=dept, governance_level=governance)
    user = User.objects.create_user(username="user_idem", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-idem-01",
        name="PC Idem",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Arquivo idem",
        scope_type="local",
        resource_id="local-idem-01",
        path="/srv/empresa/idem",
        allowed_departments=["Financeiro"],
        allowed_actions=["write"],
        allow_read=True,
        allow_write=True,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept,
        machine=machine,
        action="write",
        decision="require_approval",
        risk_level="high",
    )
    pending = ExecutionBroker().dispatch(
        tenant=tenant,
        user=user,
        department=dept,
        machine=machine,
        action="write",
        resource_scope=scope,
        payload={"path": "/srv/empresa/idem/a.txt", "content": "novo"},
    )

    broker = ExecutionBroker()
    first = broker.approve_request(
        execution_request_id=pending["request_id"],
        approver=approver,
        approved=True,
        reason="Primeira decisão.",
    )
    second = broker.approve_request(
        execution_request_id=pending["request_id"],
        approver=approver,
        approved=False,
        reason="Tentativa de reverter via retry.",
    )

    request = ExecutionRequest.objects.get(pk=pending["request_id"])
    assert first["status"] == "approved"
    assert first["idempotent"] is False
    assert second["status"] == "approved"
    assert second["idempotent"] is True
    assert request.status == "approved"
    assert ApprovalRecord.objects.filter(execution_request=request).count() == 1
    assert (
        ExecutionAuditRecord.objects.filter(execution_request=request, outcome="approved").count()
        == 1
    )


@pytest.mark.django_db
def test_execution_broker_lists_pending_requests_for_approval_queue():
    """O broker deve expor a fila de execuções pendentes para aprovação humana."""
    tenant = Tenant.objects.create(name="Empresa Fila")
    dept_fin = Department.objects.create(tenant=tenant, name="Financeiro")
    user = User.objects.create_user(username="fila_user", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-fila-01",
        name="PC Fila",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Arquivo fila",
        scope_type="local",
        resource_id="local-fila-01",
        path="/srv/empresa/financeiro/fila",
        allowed_departments=["Financeiro"],
        allowed_actions=["write"],
        allow_read=True,
        allow_write=True,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept_fin,
        machine=machine,
        action="write",
        decision="require_approval",
        risk_level="high",
    )

    ExecutionBroker().dispatch(
        tenant=tenant,
        user=user,
        department=dept_fin,
        machine=machine,
        action="write",
        resource_scope=scope,
        payload={"path": "/srv/empresa/financeiro/fila/arquivo.txt", "content": "novo"},
    )

    fila = ExecutionBroker().list_pending_requests(tenant=tenant, department=dept_fin)

    assert len(fila) == 1
    assert fila[0]["status"] == "pending_policy"
    assert fila[0]["approval_required"] is True


def _criar_pedido_pendente(sufixo: str):
    """Cria tenant, departamento, máquina e pedido de risco alto pendente."""
    tenant = Tenant.objects.create(name=f"Empresa Escopo {sufixo}")
    dept = Department.objects.create(tenant=tenant, name="Financeiro")
    user = User.objects.create_user(username=f"usuario_escopo_{sufixo}", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key=f"pc-escopo-{sufixo}",
        name="PC Escopo",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Arquivo escopo",
        scope_type="local",
        resource_id=f"local-escopo-{sufixo}",
        path="/srv/empresa/escopo",
        allowed_departments=["Financeiro"],
        allowed_actions=["write"],
        allow_read=True,
        allow_write=True,
    )
    PolicyRule.objects.create(
        tenant=tenant,
        resource_scope=scope,
        department=dept,
        machine=machine,
        action="write",
        decision="require_approval",
        risk_level="high",
    )
    pending = ExecutionBroker().dispatch(
        tenant=tenant,
        user=user,
        department=dept,
        machine=machine,
        action="write",
        resource_scope=scope,
        payload={"path": "/srv/empresa/escopo/arquivo.txt", "content": "novo"},
    )
    return tenant, dept, pending


@pytest.mark.django_db
def test_execution_broker_bloqueia_aprovador_de_outro_tenant():
    """Aprovador de outro tenant não pode decidir pedido de execução."""
    _, _, pending = _criar_pedido_pendente("cross_tenant")
    outro_tenant = Tenant.objects.create(name="Empresa Intrusa")
    outro_dept = Department.objects.create(tenant=outro_tenant, name="TI")
    intruso = User.objects.create_user(username="intruso_cross_tenant", password="secret")
    Employee.objects.create(user=intruso, department=outro_dept)

    result = ExecutionBroker().approve_request(
        execution_request_id=pending["request_id"],
        approver=intruso,
        approved=True,
        reason="Tentativa de outro tenant.",
    )

    assert result["status"] == "forbidden"
    assert ExecutionRequest.objects.get(pk=pending["request_id"]).status == "pending_policy"
    assert not ApprovalRecord.objects.filter(execution_request_id=pending["request_id"]).exists()


@pytest.mark.django_db
def test_execution_broker_bloqueia_aprovador_de_outro_departamento():
    """Aprovador de outro departamento do mesmo tenant não pode decidir."""
    tenant, _, pending = _criar_pedido_pendente("cross_dept")
    outra_dep = Department.objects.create(tenant=tenant, name="RH")
    colega = User.objects.create_user(username="colega_cross_dept", password="secret")
    Employee.objects.create(user=colega, department=outra_dep)

    result = ExecutionBroker().approve_request(
        execution_request_id=pending["request_id"],
        approver=colega,
        approved=True,
        reason="Tentativa de outro departamento.",
    )

    assert result["status"] == "forbidden"
    assert ExecutionRequest.objects.get(pk=pending["request_id"]).status == "pending_policy"


@pytest.mark.django_db
def test_execution_broker_bloqueia_aprovador_sem_vinculo():
    """Usuário sem Employee não pode aprovar pedido de risco alto."""
    _, _, pending = _criar_pedido_pendente("sem_vinculo")
    sem_vinculo = User.objects.create_user(username="sem_vinculo_escopo", password="secret")

    result = ExecutionBroker().approve_request(
        execution_request_id=pending["request_id"],
        approver=sem_vinculo,
        approved=True,
        reason="Tentativa sem vínculo.",
    )

    assert result["status"] == "forbidden"
    assert ExecutionRequest.objects.get(pk=pending["request_id"]).status == "pending_policy"


@pytest.mark.django_db
def test_execution_broker_nega_dispatch_com_departamento_de_outro_tenant():
    """Dispatch com departamento de outro tenant deve ser negado pela política."""
    tenant = Tenant.objects.create(name="Empresa Dispatch Escopo")
    outro_tenant = Tenant.objects.create(name="Outra Empresa Dispatch")
    dept_outro = Department.objects.create(tenant=outro_tenant, name="Financeiro")
    user = User.objects.create_user(username="dispatch_escopo", password="secret")
    machine = MachineInstance.objects.create(
        tenant=tenant,
        user=user,
        instance_key="pc-dispatch-escopo",
        name="PC Dispatch",
    )
    scope = ResourceScope.objects.create(
        tenant=tenant,
        name="Escopo dispatch",
        scope_type="local",
        resource_id="local-dispatch-escopo",
        path="/srv/empresa/dispatch",
        allowed_departments=["Financeiro"],
        allowed_actions=["write"],
        allow_read=True,
        allow_write=True,
    )

    resposta = ExecutionBroker().dispatch(
        tenant=tenant,
        user=user,
        department=dept_outro,
        machine=machine,
        action="write",
        resource_scope=scope,
        payload={"content": "novo"},
    )

    assert resposta["status"] == "denied"
