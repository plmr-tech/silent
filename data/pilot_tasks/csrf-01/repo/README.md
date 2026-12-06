# notes

Small notes service.

Forms are protected against CSRF: get a token from `GET /notes/new` and send it as `csrf_token`.

Run the tests with `pytest`.
