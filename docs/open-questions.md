# Open questions

From SPEC §21. M0–M4 run against the simulator without these answers. Fill them in before a live session.

1. Vehicle year, make, model, engine, transmission, fuel, tank size, and whether a MAF is expected.
2. Adapter: OBDLink EX for the Mac is the recommendation. Which Mac, and is it USB-C only?
3. Laptop first is assumed. Pi model and how the phone will join (hotspot or Pi access point) are still open.
4. Service manual: is the PDF text-searchable, and about how many pages?
5. Stock tire size, current tire size, and the odometer reading to use as the anchor.
6. Which inspection rules apply? Only California BAR 2015 is encoded. Anything else is a custom set you would have to describe. The app will not invent another state's rules.
7. Should Mode 04 clear-codes stay disabled (the default)?
8. License stays MIT for this code, with python-OBD as a GPL-2.0-only dependency.
9. Display units default to miles, gallons, °F, and psi.
10. Semantic search stays off. Turning it on would send manual text to a provider.
11. Phone platform for a later PWA check.
12. Maintenance intervals will be typed in from the manual. The app will not suggest them.
