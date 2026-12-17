#!/usr/bin/env bash
set -euo pipefail

RELEASE_NAME="webapp"
CHART_DIR="./helm/webapp"
NAMESPACE="mepg2w"

if ! command -v helm &> /dev/null; then
    echo "Hiba: A Helm nincs telepítve!"
    exit 1
fi

echo "Alkalmazás telepítése / frissítése a(z) '$NAMESPACE' névtérbe..."
helm upgrade --install "$RELEASE_NAME" "$CHART_DIR" \
  --namespace "$NAMESPACE" \
  --create-namespace

echo "--- Helm release státusz ---"
helm status "$RELEASE_NAME" -n "$NAMESPACE"

echo "--- Futó erőforrások ---"
kubectl get all -n "$NAMESPACE"
