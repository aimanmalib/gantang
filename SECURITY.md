# Security

Please do not open a public issue for a security problem. Use
[private vulnerability reporting](https://github.com/aimanmalib/gantang/security/advisories/new). You get an answer within a week.

What matters most here:

- a question that makes a service connect to an address that is not public (`teras/pagar.py` is meant to stop that);
- a question that makes the server read or return something other than the sources it names;
- a way to make the registration tool sign something else than a registration on Ethereum Sepolia.

The signing key is not in this repository, in the image or on the server that answers. Problems in Telegraph's node, contracts or kit belong to
[their own project](https://github.com/telegraphprotocol). Please do not run load tests against the live server: the network uses it.
