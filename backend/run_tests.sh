#!/bin/bash
# Aivenir Backend - Test run script

echo "🧪 Running Aivenir Backend Tests..."
echo "========================================"
echo ""

# Run test (uv run automatically using .venv)
uv run pytest tests/ -v --cov=app --cov-report=term-missing --cov-report=html

# Show coverage summary
echo ""
echo "📊 Coverage Report:"
echo "  - View detailed report: htmlcov/index.html"
echo ""
echo "✅ Tests Complete!"
