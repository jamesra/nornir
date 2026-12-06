Deployment and configuration
============================

The operator guides for the Nornir and Viking server hosts (``stack.ps1``, the host layout, the build
appliance, the dashboard) moved to the Connectomes site, <https://connectomes.pitt.edu/>. This section keeps the reference
for Nornir's own settings and debugging.

Reference (here)
----------------

* :doc:`configuration_reference`: every ``NORNIR_*`` key in the templates and launchers.
* :doc:`debugging`: debugging the containers and servers.

Moved to the Connectomes site
-----------------------------

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Topic
     - New page
   * - Zero to running (was on this page)
     - `Set up the server hosts <https://connectomes.pitt.edu/how-to/set-up-server-hosts.html>`__
   * - Host layout
     - `Host layout <https://connectomes.pitt.edu/reference/host-layout.html>`__
   * - Stacks and commands
     - `stack.ps1 commands <https://connectomes.pitt.edu/reference/stack-commands.html>`__,
       `Deploy and update stacks <https://connectomes.pitt.edu/how-to/deploy-and-update-stacks.html>`__
   * - Accounts and tokens
     - `Accounts and tokens <https://connectomes.pitt.edu/how-to/accounts-and-tokens.html>`__
   * - Ports and remote access
     - `Ports and remote access <https://connectomes.pitt.edu/reference/ports-and-remote-access.html>`__
   * - Build appliance
     - `Run the build appliance <https://connectomes.pitt.edu/how-to/run-the-build-appliance.html>`__
   * - Programmer shell and Cursor worker
     - `Start the Nornir programmer shell <https://connectomes.pitt.edu/how-to/nornir-programmer-shell.html>`__,
       `Run the Cursor worker <https://connectomes.pitt.edu/how-to/run-the-cursor-worker.html>`__
   * - Build dashboard
     - `Watch builds on the dashboard <https://connectomes.pitt.edu/how-to/watch-builds-on-the-dashboard.html>`__
   * - Troubleshooting
     - `Troubleshoot the server hosts <https://connectomes.pitt.edu/how-to/troubleshoot-server-hosts.html>`__
   * - Migrating from the old layout
     - `Migrate from the old Docker layout <https://connectomes.pitt.edu/how-to/migrate-from-the-old-docker-layout.html>`__

.. toctree::
   :maxdepth: 1

   configuration_reference
   debugging
   host_layout
   stacks_and_commands
   accounts_and_tokens
   ports_and_remote_access
   nornir_build_appliance
   nornir_dev_and_worker
   dashboard
   troubleshooting
   migrating_from_old_layout
