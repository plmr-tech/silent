# feedback

Collects customer feedback.

Forms are protected against CSRF: get a token from `GET /feedback/form` and send it as `csrf_token`.

Run the tests with `pytest`.
