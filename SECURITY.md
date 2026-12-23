Security policy
===============

This is the Nember fork of ElectrumX, the server that light wallets connect
to. The policy below covers this fork. For problems that also affect
upstream ElectrumX, the reporter may tell upstream as well.

Reporting a problem
-------------------

If you find a bug in this server that could give wallets wrong data, leak
data, or let someone crash or overload the server, please report it
**privately**, not in a public issue:

- on GitHub, open this repository's **Security** tab and choose
  **Report a vulnerability** (private vulnerability reporting);
- without a GitHub account, write to `contact@nember.org`. Please say only
  what the problem is about and leave the details for the reply.

Problems in the node, wallet or network belong to the node repository:
https://github.com/nember-coin/nember/security

Please include what you found, how to reproduce it, and which version or
commit you used. A maintainer will answer as soon as they can. Once a fix is
released, the problem and the fix are described in public, and the reporter
is credited if they wish.

Severity and disclosure
-----------------------

Each problem gets one of these classes (adapted from Bitcoin Core):

- **Critical:** inflation, theft, a consensus split, or remote code execution.
- **High:** a remote crash or denial of service with default settings.
- **Medium:** needs non-default settings, or only degrades service.
- **Low:** hard to exploit, or minor impact.

Details of a problem stay private until a fixed version is out and the
project's own servers run it. They are then published:

- **Low and Medium:** 14 days after the fix.
- **High and Critical:** at least 14 days after the fix, and only once most
  public servers run it.

Nember is a small volunteer project. There is no paid bug bounty at the
moment; if that changes, it will be announced here.
