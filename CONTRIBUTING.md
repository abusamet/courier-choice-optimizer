# Contributing

Thanks for helping improve Courier Choice Optimizer.

1. Fork, branch, and make your change with tests.
2. Run `python -m unittest discover -s tests -v` and
   `python -m compileall courier_choice_optimizer tests` — both must pass.
3. Standard library only; Python 3.9+ compatible.
4. Never commit real negotiated rate cards, customer data, or invented
   courier prices. Sample data must use obviously fictional couriers.
5. Keep output deterministic: stable sorting and tie-breaks everywhere.
6. Open a pull request describing the change and its test coverage.
