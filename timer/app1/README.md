# App1 experiment

The two folders preserve the registration and background task classes from the two WP8.1 C# versions. They are reference excerpts. The original Visual Studio solution included machine-specific data and private deployment material, so this archive omits it. For a runnable silent test use [Timer Trace](../trace/README.md).

The 1.0.0.9 registrar also created a UserPresent trigger. It could fire on unlock. In 1.0.0.12, the old screen-on name remains for cleanup and only the repeating timer is registered. Both task bodies attempt a local toast and append a log. An observed toast can wake the display. Neither experiment is a clean measurement of unattended sleep.
