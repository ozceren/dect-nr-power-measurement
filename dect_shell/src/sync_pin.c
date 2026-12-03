#include <zephyr/kernel.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/shell/shell.h>

#define SYNC_PIN 2   /* D2 = P0.02 */


static const struct device *sync_gpio = DEVICE_DT_GET(DT_NODELABEL(gpio0));

static int sync_pin_init(void)
{
	if (!device_is_ready(sync_gpio)) {
		return -ENODEV;
	}
	int ret = gpio_pin_configure(sync_gpio, SYNC_PIN, GPIO_OUTPUT_INACTIVE);
	printk("sync_pin_init ret=%d\n", ret);
	return ret;
}

SYS_INIT(sync_pin_init, APPLICATION, CONFIG_APPLICATION_INIT_PRIORITY);


void sync_pulse(void)
{
	gpio_pin_set_raw(sync_gpio, SYNC_PIN, 1);
	k_msleep(200);   /* 200 ms HIGH */
	gpio_pin_set_raw(sync_gpio, SYNC_PIN, 0);
}


static int cmd_sync_pulse(const struct shell *sh, size_t argc, char **argv)
{
	sync_pulse();
	return 0;
}
SHELL_CMD_REGISTER(sync_pulse, NULL, "Sync pulse on D2", cmd_sync_pulse);


static int cmd_hi(const struct shell *sh, size_t argc, char **argv)
{
	gpio_pin_configure(sync_gpio, SYNC_PIN, GPIO_OUTPUT_INACTIVE);
	gpio_pin_set_raw(sync_gpio, SYNC_PIN, 1);
	shell_print(sh, "D2 HIGH, read: %d", gpio_pin_get_raw(sync_gpio, SYNC_PIN));
	return 0;
}

static int cmd_lo(const struct shell *sh, size_t argc, char **argv)
{
	gpio_pin_configure(sync_gpio, SYNC_PIN, GPIO_OUTPUT_INACTIVE);
	gpio_pin_set_raw(sync_gpio, SYNC_PIN, 0);
	shell_print(sh, "D2 LOW, read: %d", gpio_pin_get_raw(sync_gpio, SYNC_PIN));
	return 0;
}

SHELL_CMD_REGISTER(sync_hi, NULL, "D2 HIGH", cmd_hi);
SHELL_CMD_REGISTER(sync_lo, NULL, "D2 LOW", cmd_lo);