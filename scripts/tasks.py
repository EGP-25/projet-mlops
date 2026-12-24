"""Point d'entrée unique des tâches, utilisable sous Windows et Linux."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def load_workers() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    from aml.config import load_params

    return int(load_params()["serving"].get("workers", 1))


def run(args: list[str], check: bool = True) -> int:
    print("+", " ".join(args))
    completed = subprocess.run(args, cwd=ROOT, check=False)
    if check and completed.returncode != 0:
        raise SystemExit(completed.returncode)
    return completed.returncode


def main() -> None:
    parser = argparse.ArgumentParser(description="Tâches AML Intelligence")
    parser.add_argument("task")
    parser.add_argument("--version", dest="version")
    parser.add_argument("--from", dest="date_from")
    parser.add_argument("--to", dest="date_to")
    parser.add_argument("--bootstrap", action="store_true")
    args = parser.parse_args()
    task = args.task

    if task == "setup":
        run([PYTHON, "-m", "pip", "install", "-e", "."])
        run([PYTHON, "-m", "pip", "install", "-r", "requirements-dev.txt"])
    elif task == "lint":
        run([PYTHON, "-m", "ruff", "check", "src", "tests", "scripts"])
    elif task == "test":
        run([PYTHON, "-m", "pytest", "-q"])
    elif task == "audit":
        run([PYTHON, "scripts/audit_dataset.py", "data/raw/HI-Small_Trans.csv"])
    elif task == "data":
        run(["dvc", "pull"])
    elif task == "repro":
        run(["dvc", "repro"])
    elif task == "experiments":
        run([PYTHON, "scripts/run_experiments.py"])
    elif task == "promote":
        cmd = [PYTHON, "scripts/promote.py"]
        if args.bootstrap:
            cmd.append("--bootstrap")
        if args.version:
            cmd += ["--version", args.version]
        run(cmd)
    elif task == "rollback":
        if not args.version:
            raise SystemExit("rollback exige --version N")
        run([PYTHON, "scripts/rollback.py", args.version])
    elif task == "export":
        run([PYTHON, "scripts/export_champion.py"])
    elif task == "api":
        workers = str(load_workers())
        run(
            [
                PYTHON,
                "-m",
                "uvicorn",
                "aml.serving.app:app",
                "--host",
                "0.0.0.0",
                "--port",
                "8000",
                "--workers",
                workers,
            ]
        )
    elif task == "ui":
        npm = "npm.cmd" if sys.platform == "win32" else "npm"
        if not (ROOT / "web" / "node_modules").exists():
            run([npm, "install", "--prefix", "web"])
        run([npm, "run", "dev", "--prefix", "web"])
    elif task == "mlflow":
        run(
            [
                PYTHON,
                "-m",
                "mlflow",
                "server",
                "--backend-store-uri",
                "sqlite:///mlflow/mlflow.db",
                "--default-artifact-root",
                "./mlflow/artifacts",
                "--port",
                "5000",
            ]
        )
    elif task == "flow":
        cmd = [PYTHON, "-m", "aml.flows.daily_scoring"]
        if args.date_from:
            cmd += ["--from", args.date_from]
        if args.date_to:
            cmd += ["--to", args.date_to]
        run(cmd)
    elif task == "drift-demo":
        run([PYTHON, "scripts/simulate_drift.py"])
    elif task == "latency":
        run([PYTHON, "scripts/latency_check.py"])
    elif task == "docker-build":
        npm = "npm.cmd" if sys.platform == "win32" else "npm"
        if not (ROOT / "web" / "node_modules").exists():
            run([npm, "install", "--prefix", "web"])
        run([npm, "run", "build", "--prefix", "web"])
        run(["docker", "build", "-f", "Dockerfile.api", "-t", "aml-api:local", "."])
        run(["docker", "build", "-f", "Dockerfile.ui", "-t", "aml-ui:local", "."])
    elif task == "docker-up":
        run(["docker", "compose", "up", "-d"])
    elif task == "docker-smoke":
        run([PYTHON, "scripts/docker_smoke.py"])
    elif task == "kind-up":
        run(["kind", "create", "cluster", "--config", "k8s/kind-config.yaml"])
    elif task == "kind-deploy":
        run(["kind", "load", "docker-image", "aml-api:local"])
        run(["kubectl", "apply", "-f", "k8s/namespace.yaml"])
        key = ""
        env_path = ROOT / ".env"
        if env_path.exists():
            for raw in env_path.read_text(encoding="utf-8").splitlines():
                line = raw.strip()
                if line.startswith("AML_API_KEYS="):
                    key = line.split("=", 1)[1].split(",")[0].strip()
        if not key:
            raise SystemExit("AML_API_KEYS absent de .env")
        # Le secret est appliqué sans être écrit dans le dépôt ni affiché.
        rendered = subprocess.run(
            [
                "kubectl",
                "create",
                "secret",
                "generic",
                "aml-secret",
                "-n",
                "aml",
                f"--from-literal=AML_API_KEYS={key}",
                "--dry-run=client",
                "-o",
                "yaml",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        applied = subprocess.run(
            ["kubectl", "apply", "-f", "-"],
            cwd=ROOT,
            input=rendered.stdout,
            check=False,
            text=True,
        )
        if applied.returncode != 0:
            raise SystemExit(applied.returncode)
        for manifest in (
            "k8s/configmap.yaml",
            "k8s/deployment-api.yaml",
            "k8s/service-api.yaml",
        ):
            run(["kubectl", "apply", "-f", manifest])
    elif task == "kind-undo":
        run(["kubectl", "rollout", "undo", "deployment/aml-api", "-n", "aml"])
    elif task == "clean":
        print("Nettoyage local : supprimer data/interim, data/processed, models, mlflow si besoin.")
    else:
        raise SystemExit(f"Tâche inconnue : {task}")


if __name__ == "__main__":
    main()
