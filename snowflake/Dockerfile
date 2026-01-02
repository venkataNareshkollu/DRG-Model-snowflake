FROM ghcr.io/snowflake-labs/snowpark-python:latest

WORKDIR /opt/empowerhealth

# Install app dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY app app
COPY core core
COPY config config

# Optionally copy normalized tables if you want them baked in.
# For Snowflake deployments we expect to read from a stage instead.
# COPY data/normalized_tables data/normalized_tables

# Default command runs Streamlit; port is set in service spec env.
CMD ["streamlit", "run", "app/app_test.py", "--server.port=8501", "--server.address=0.0.0.0"]


