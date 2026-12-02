FROM hashicorp/terraform:1.17.3 AS terraform

FROM python:3.12-slim
COPY --from=terraform /bin/terraform /usr/local/bin/terraform
WORKDIR /app

# Download the AWS provider at build time so provisioning never needs the internet.
COPY terraform/dev-workspace/main.tf /tmp/mirror/main.tf
RUN terraform -chdir=/tmp/mirror providers mirror /opt/tf-mirror && rm -rf /tmp/mirror \
 && printf 'provider_installation {\n  filesystem_mirror {\n    path = "/opt/tf-mirror"\n  }\n}\n' > /etc/terraformrc
ENV TF_CLI_CONFIG_FILE=/etc/terraformrc

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY api api
COPY worker worker
COPY terraform terraform
RUN useradd --create-home app && mkdir /state && chown app /state
USER app
CMD ["uvicorn", "api.app:app", "--host", "0.0.0.0", "--port", "8000"]
