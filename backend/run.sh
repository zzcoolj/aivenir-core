#!/bin/bash

# Aivenir Backend start script

echo "🚀 Starting Aivenir Backend..."

# Check for dependencies and synchronize virtual environments
echo "📦 Syncing dependencies with uv..."
uv sync

# Check .env files
if [ ! -f ".env" ]; then
    echo "⚠️  .env file not found. Copying from .env.example..."
    cp .env.example .env
    echo "⚠️  Please edit .env and add OPENROUTER_API_KEY; Web Search additionally needs TAVILY_API_KEY"
fi

# Start service
echo "✅ Starting FastAPI server on port 8000..."
uv run python main.py
