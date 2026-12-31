// SPDX-License-Identifier: GPL-2.0-only
/*
 * oFono plugin: name the modems after their SIM slot.
 *
 * The binder plugin leaves the names empty, so the Calls app shows the IMEI
 * when it asks which SIM to use. The declarations are copied from the oFono
 * headers to build this without the oFono sources.
 */

struct ofono_modem;

struct ofono_watch {
	const char *path;
	struct ofono_modem *modem;
	/* More fields follow, not used here */
};

typedef void (*ofono_watch_cb_t)(struct ofono_watch *watch, void *user_data);

struct ofono_plugin_desc {
	const char *name;
	const char *description;
	const char *version;
	int priority;
	int (*init)(void);
	void (*exit)(void);
	void *debug_start;
	void *debug_stop;
};

extern struct ofono_watch *ofono_watch_new(const char *path);
extern void ofono_watch_unref(struct ofono_watch *watch);
extern unsigned long ofono_watch_add_modem_changed_handler(
	struct ofono_watch *watch, ofono_watch_cb_t cb, void *user_data);
extern void ofono_watch_remove_handler(struct ofono_watch *watch,
	unsigned long id);
extern void ofono_modem_set_name(struct ofono_modem *modem, const char *name);

static struct {
	const char *path;
	const char *name;
	struct ofono_watch *watch;
	unsigned long handler;
} slots[] = {
	{ .path = "/ril_0", .name = "SIM 1" },
	{ .path = "/ril_1", .name = "SIM 2" },
};

#define SLOTS (sizeof(slots) / sizeof(slots[0]))

static void set_name(struct ofono_watch *watch, void *name)
{
	if (watch->modem)
		ofono_modem_set_name(watch->modem, name);
}

static int sim_names_init(void)
{
	unsigned int i;

	for (i = 0; i < SLOTS; i++) {
		slots[i].watch = ofono_watch_new(slots[i].path);
		slots[i].handler = ofono_watch_add_modem_changed_handler(
			slots[i].watch, set_name, (void *)slots[i].name);
		set_name(slots[i].watch, (void *)slots[i].name);
	}

	return 0;
}

static void sim_names_exit(void)
{
	unsigned int i;

	for (i = 0; i < SLOTS; i++) {
		ofono_watch_remove_handler(slots[i].watch, slots[i].handler);
		ofono_watch_unref(slots[i].watch);
	}
}

/* oFono loads plugins that were made for its own or an older version */
__attribute__((visibility("default")))
struct ofono_plugin_desc ofono_plugin_desc = {
	.name = "spes_sim_names",
	.description = "Name the modems after their SIM slot",
	.version = "1.21",
	.init = sim_names_init,
	.exit = sim_names_exit,
};
