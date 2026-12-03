#!/bin/sh
# Part 2. Create the student VM if needed, then start the same Docker stack over HTTPS.
# Postgres and pgAdmin are not opened. After the demo: az vm deallocate -g dublinbike -n dublinbike
set -eu
cd "$(dirname "$0")/.."

GROUP=dublinbike
VM=dublinbike
LOCATION=northeurope

if ! command -v az >/dev/null; then
    echo "Install the Azure CLI and run: az login" >&2
    exit 1
fi
az account show >/dev/null

if ! az group show -n "$GROUP" >/dev/null 2>&1; then
    az group create -n "$GROUP" -l "$LOCATION" >/dev/null
fi

if ! az vm show -g "$GROUP" -n "$VM" >/dev/null 2>&1; then
    az vm create \
        -g "$GROUP" -n "$VM" \
        --image Ubuntu2404 \
        --size Standard_B2s \
        --admin-username azureuser \
        --generate-ssh-keys \
        --public-ip-sku Standard \
        --custom-data cloud-init.yaml \
        --nsg-rule SSH
    az vm open-port -g "$GROUP" -n "$VM" --port 80 --priority 100
    az vm open-port -g "$GROUP" -n "$VM" --port 443 --priority 110
fi

IP=$(az vm show -g "$GROUP" -n "$VM" -d --query publicIps -o tsv)
HOST="${IP}.sslip.io"
echo "VM address: https://${HOST}"

# Docker install from cloud-init can still be running on a new VM.
for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
    if ssh -o StrictHostKeyChecking=accept-new "azureuser@${IP}" sudo docker info >/dev/null 2>&1; then
        break
    fi
    sleep 15
done
ssh "azureuser@${IP}" sudo docker info >/dev/null

rsync -az --delete \
    --exclude .git --exclude data/'*.zip' --exclude staticfiles --exclude __pycache__ --exclude '*/__pycache__' \
    ./ "azureuser@${IP}:DublinBike/"

ssh "azureuser@${IP}" "cd DublinBike && \
    sed -i '/^DJANGO_DEBUG=/d;/^ALLOWED_HOSTS=/d;/^CSRF_TRUSTED_ORIGINS=/d;/^SITE_ADDRESS=/d' .env && \
    printf '%s\n' 'DJANGO_DEBUG=False' 'ALLOWED_HOSTS=${HOST}' 'CSRF_TRUSTED_ORIGINS=https://${HOST}' 'SITE_ADDRESS=${HOST}' >> .env && \
    sudo docker compose -f compose.yaml -f compose.azure.yaml up -d --build db web caddy && \
    sudo docker compose -f compose.yaml -f compose.azure.yaml exec -T web python manage.py migrate && \
    sudo docker compose -f compose.yaml -f compose.azure.yaml exec -T web python manage.py load_data"

echo "Open https://${HOST}"
echo "When the demo is over: az vm deallocate -g ${GROUP} -n ${VM}"
