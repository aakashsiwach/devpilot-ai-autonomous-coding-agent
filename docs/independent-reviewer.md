# Independent reviewer configuration

The coding graph can use a separately hosted reviewer model for the structured review node.

## Configuration

Set these values in the backend environment:

- `REVIEWER_ENABLED=true`
- `REVIEWER_BASE_URL=https://your-openai-compatible-review-endpoint/v1`
- `REVIEWER_MODEL=your-review-model`
- `REVIEWER_API_KEY=<separate-secret>`

The endpoint must use HTTPS, must differ from the generation endpoint, and the reviewer credential must differ from the generation credential. The endpoint must implement the OpenAI-compatible Chat Completions/structured-output interface used by LangChain ChatOpenAI. Configure the exact model name supported by that endpoint.

When the flag is enabled, missing credentials, invalid endpoint configuration or provider failures cause the review node to fail. It never silently falls back to the code-generation model. This is deliberately fail-closed so the workflow cannot misrepresent a generator self-review as an independent review.

When the flag is disabled, the previous compatibility mode remains: a second structured review call uses the generator model. The review payload records `review_mode` and `review_model` so downstream audit views can distinguish the two modes.

## What remains to validate

A different URL/key establishes separate configuration, not proof of model quality or provider independence. Before production, verify the endpoint is operated independently, pin the model/version, record availability and token/cost metrics, and calibrate the reviewer against labeled patch fixtures with false-approval/false-rejection measurements. A reviewer model must not have direct tools, repository write credentials or sandbox access.
