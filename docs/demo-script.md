# Officer demo

Sign in as `officer@demo.pk` with `Demo@1234`. In Simulation controls,
select Demo North Orchard and reset it before a new demonstration.

1. Run Rain forecast. Read the story and check that Advisory shows **Wait: rain expected**.
2. Run Rain did not come. The recommendation changes to **Irrigate now** and explains why.
3. Run Reset scenario, then Heat wave. The higher temperature lowers the irrigation trigger and raises an alert.
4. Run Hot dry day. Show how the forecast changes the water balance and the irrigation decision.
5. Switch to Demo East Orchard for Clogged emitter. Show the alert for irrigation that delivered very little water.
6. Run Soil changes on Demo North Orchard. Open Soil moisture to see the trigger and held-out prediction error before and after calibration. Open Compare models to see all three held-out results after running the manual training command.
7. Open Notifications to review and mark messages as read. Sign in as the farmer to see notifications for that farmer's orchards.

The manual controls can add rain, log irrigation, inject a sensor fault, change
soil or orchard age, or advance simulated time. Reset scenario restores the
selected orchard's starting settings and removes its generated scenario readings
and events. Notifications remain visible as a record of the demonstration.
Use Download CSV report under Advisory to export recorded events and your notifications.
