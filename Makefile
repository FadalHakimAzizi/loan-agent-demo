.PHONY: eval

# Calls the real AI service and uses quota. Without make: uv run python -m evals
eval:
	uv run python -m evals
