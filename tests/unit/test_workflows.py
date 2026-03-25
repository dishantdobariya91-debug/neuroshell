"""Tests for workflow packs — legal, email, IT ops."""
from __future__ import annotations
import pytest
from unittest.mock import patch, MagicMock
from neuroshell.workflows.base import Workflow, WorkflowStep, WorkflowResult


class TestWorkflowBase:
    def test_workflow_step_defaults(self):
        s = WorkflowStep(name="send", command="send email to x@y.com")
        assert s.on_fail == "stop"

    def test_workflow_result_fields(self):
        r = WorkflowResult(
            workflow_id="test", name="test", success=True,
            steps_run=2, steps_ok=2, steps_failed=0,
        )
        assert r.success is True
        assert r.steps_ok == 2

    def test_run_with_context_formats_commands(self):
        from neuroshell.core.enums import ExecutionStatus, Platform
        from neuroshell.core.models import ExecutionResult

        class SimpleWF(Workflow):
            name  = "test_wf"
            steps = [WorkflowStep(name="step1", command="send email to {email}")]

        mock_result = ExecutionResult(
            plan_id="x", status=ExecutionStatus.SUCCESS,
            output={"sent": True}, platform=Platform.LINUX,
        )
        with patch("neuroshell.pipeline.pro.PipelineOrchestrator.run",
                   return_value=mock_result):
            result = SimpleWF().run({"email": "test@test.com"})
        assert result.steps_run == 1
        assert result.steps_ok  == 1
        assert result.success   is True

    def test_step_failure_with_stop_halts_workflow(self):
        from neuroshell.core.enums import ExecutionStatus, Platform
        from neuroshell.core.models import ExecutionResult

        class TwoStepWF(Workflow):
            name  = "two_step"
            steps = [
                WorkflowStep(name="fail_step", command="send email to {email}", on_fail="stop"),
                WorkflowStep(name="never_reached", command="find files"),
            ]

        mock_fail = ExecutionResult(
            plan_id="x", status=ExecutionStatus.FAILED,
            error="SMTP not configured", platform=Platform.LINUX,
        )
        with patch("neuroshell.pipeline.pro.PipelineOrchestrator.run",
                   return_value=mock_fail):
            result = TwoStepWF().run({"email": "t@t.com"})
        assert result.success      is False
        assert result.steps_run    == 1    # stopped after first
        assert result.steps_failed == 1

    def test_step_failure_with_skip_continues(self):
        from neuroshell.core.enums import ExecutionStatus, Platform
        from neuroshell.core.models import ExecutionResult

        class SkipWF(Workflow):
            name  = "skip_wf"
            steps = [
                WorkflowStep(name="fail_skip", command="clio task", on_fail="skip"),
                WorkflowStep(name="continue",  command="find files"),
            ]

        call_count = [0]
        def mock_run(cmd, **kwargs):
            call_count[0] += 1
            status = ExecutionStatus.FAILED if call_count[0] == 1 else ExecutionStatus.SUCCESS
            return ExecutionResult(plan_id="x", status=status,
                                   output={}, platform=Platform.LINUX,
                                   error="fail" if call_count[0] == 1 else "")

        with patch("neuroshell.pipeline.pro.PipelineOrchestrator.run", side_effect=mock_run):
            result = SkipWF().run({})
        assert result.steps_run == 2    # both ran

    def test_dry_run_flag_passed(self):
        from neuroshell.core.enums import ExecutionStatus, Platform
        from neuroshell.core.models import ExecutionResult

        called_with = []
        def mock_run(cmd, dry_run=False, **kwargs):
            called_with.append(dry_run)
            return ExecutionResult(plan_id="x", status=ExecutionStatus.SUCCESS,
                                   output={}, platform=Platform.LINUX)

        class SimpleWF(Workflow):
            name  = "test"
            steps = [WorkflowStep(name="s", command="find files")]

        with patch("neuroshell.pipeline.pro.PipelineOrchestrator.run", side_effect=mock_run):
            SimpleWF().run({}, dry_run=True)
        assert called_with[0] is True


class TestLegalWorkflows:
    def test_import_all_legal(self):
        from neuroshell.workflows.legal import (
            ClientEmailWorkflow, CaseTaskWorkflow,
            DocumentUploadWorkflow, IntakeEmailWorkflow,
            USCISFormWorkflow, LEGAL_WORKFLOWS, get_workflow,
        )
        assert len(LEGAL_WORKFLOWS) == 5

    def test_get_workflow_by_name(self):
        from neuroshell.workflows.legal import get_workflow
        wf = get_workflow("client_email")
        assert wf.name == "client_email"

    def test_get_unknown_workflow_raises(self):
        from neuroshell.workflows.legal import get_workflow
        with pytest.raises(ValueError, match="Unknown workflow"):
            get_workflow("nonexistent_workflow_xyz")

    def test_client_email_has_two_steps(self):
        from neuroshell.workflows.legal import ClientEmailWorkflow
        assert len(ClientEmailWorkflow().steps) == 2

    def test_uscis_form_workflow_exists(self):
        from neuroshell.workflows.legal import USCISFormWorkflow
        wf = USCISFormWorkflow()
        assert wf.name == "uscis_form"
        assert len(wf.steps) >= 2

    def test_intake_workflow_steps(self):
        from neuroshell.workflows.legal import IntakeEmailWorkflow
        wf = IntakeEmailWorkflow()
        step_names = [s.name for s in wf.steps]
        assert "send_welcome" in step_names
        assert "log_intake" in step_names

    def test_case_task_has_email_notification(self):
        from neuroshell.workflows.legal import CaseTaskWorkflow
        wf    = CaseTaskWorkflow()
        cmds  = [s.command for s in wf.steps]
        assert any("email" in c for c in cmds)


class TestEmailWorkflows:
    def test_follow_up_workflow(self):
        from neuroshell.workflows.email_automation import FollowUpWorkflow
        wf = FollowUpWorkflow()
        assert any("remind" in s.command or "schedule" in s.command
                   for s in wf.steps)

    def test_alert_email_workflow(self):
        from neuroshell.workflows.email_automation import AlertEmailWorkflow
        wf = AlertEmailWorkflow()
        assert any("email" in s.command for s in wf.steps)

    def test_email_workflows_registry(self):
        from neuroshell.workflows.email_automation import EMAIL_WORKFLOWS
        assert "follow_up"   in EMAIL_WORKFLOWS
        assert "alert_email" in EMAIL_WORKFLOWS


class TestITOpsWorkflows:
    def test_server_health_workflow(self):
        from neuroshell.workflows.it_ops import ServerHealthCheckWorkflow
        wf    = ServerHealthCheckWorkflow()
        cmds  = [s.command for s in wf.steps]
        assert any("ssh" in c.lower() for c in cmds)

    def test_incident_workflow_notifies_and_escalates(self):
        from neuroshell.workflows.it_ops import IncidentWorkflow
        wf    = IncidentWorkflow()
        names = [s.name for s in wf.steps]
        assert "notify_team"   in names
        assert "escalate_oncall" in names

    def test_it_workflows_registry(self):
        from neuroshell.workflows.it_ops import IT_WORKFLOWS
        assert "server_health"     in IT_WORKFLOWS
        assert "incident_response" in IT_WORKFLOWS


class TestGitignore:
    def test_env_in_gitignore(self):
        content = open('.gitignore').read()
        assert '.env' in content

    def test_secrets_protected(self):
        content = open('.gitignore').read()
        for secret in ['.env', '*.pem', '*.key', 'id_rsa']:
            assert secret in content

    def test_venv_in_gitignore(self):
        content = open('.gitignore').read()
        assert 'venv/' in content
