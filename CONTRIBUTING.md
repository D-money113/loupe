# Contributing

Thanks for helping. Good ways to start:

- **Report a wrong result.** Open an issue and say what the picture really is. Share only media you have the right to share, and
  nothing private.
- **Report how a phone behaves.** Tell us the model, the Android or iOS version, and what happened.
- **Improve the code or the guides.** For anything large, open an issue first so we can agree on the direction.

## Pull requests

1. Fork the repository and make a branch.
2. Make the change, with a test if it affects behaviour. See [docs/development.md](docs/development.md).
3. If you touch `frontend/`, run `npm run build` and commit `backend/static` too.
4. If you change a detection weight, include before and after numbers from `scripts/evaluate.py` on pictures you did not tune on.

Text in the app should be plain, short and honest about uncertainty.

## License of contributions

You keep the copyright to your work. By opening a pull request, you confirm that you have the right to contribute it, and you agree
that it is licensed under the AGPL-3.0, and that D-money113 may also offer it under other licenses, including commercial ones. This
lets the project stay open while its author can still sell it.
