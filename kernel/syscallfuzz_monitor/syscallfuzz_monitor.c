// SPDX-License-Identifier: GPL-2.0
#include <linux/init.h>
#include <linux/kallsyms.h>
#include <linux/kprobes.h>
#include <linux/module.h>
#include <linux/moduleparam.h>
#include <linux/ptrace.h>
#include <linux/rcupdate.h>
#include <linux/sched.h>
#include <linux/types.h>

static int target_tgid = -1;
module_param(target_tgid, int, 0644);
MODULE_PARM_DESC(target_tgid, "TGID to monitor, or -1 for every process");

static long syscall_nr = 79;
module_param(syscall_nr, long, 0644);
MODULE_PARM_DESC(syscall_nr, "Syscall number label to print with monitor events");

static char syscall_symbol[KSYM_NAME_LEN] = "__x64_sys_getcwd";
module_param_string(syscall_symbol, syscall_symbol, sizeof(syscall_symbol), 0644);
MODULE_PARM_DESC(syscall_symbol, "Kernel syscall wrapper symbol to probe");

static bool log_args = true;
module_param(log_args, bool, 0644);
MODULE_PARM_DESC(log_args, "Log x86_64 syscall arguments on syscall entry");

static bool should_log(void)
{
	if (target_tgid >= 0 && current->tgid != target_tgid)
		return false;
	return true;
}

static int syscallfuzz_entry(struct kretprobe_instance *instance, struct pt_regs *regs)
{
	(void)instance;
	if (!should_log())
		return 1;

#if defined(CONFIG_X86_64)
	if (log_args) {
		const struct pt_regs *syscall_regs = (const struct pt_regs *)regs->di;

		pr_info_ratelimited("syscallfuzz_monitor enter tgid=%d pid=%d comm=%s nr=%ld args=%lx,%lx,%lx,%lx,%lx,%lx\n",
			current->tgid, current->pid, current->comm, syscall_nr,
			syscall_regs->di, syscall_regs->si, syscall_regs->dx,
			syscall_regs->r10, syscall_regs->r8, syscall_regs->r9);
		return 0;
	}
#endif
	pr_info_ratelimited("syscallfuzz_monitor enter tgid=%d pid=%d comm=%s nr=%ld\n",
		current->tgid, current->pid, current->comm, syscall_nr);
	return 0;
}

static int syscallfuzz_return(struct kretprobe_instance *instance, struct pt_regs *regs)
{
	(void)instance;

	pr_info_ratelimited("syscallfuzz_monitor exit tgid=%d pid=%d comm=%s nr=%ld ret=%ld\n",
		current->tgid, current->pid, current->comm, syscall_nr,
		(long)regs_return_value(regs));
	return 0;
}

static struct kretprobe syscallfuzz_probe = {
	.handler = syscallfuzz_return,
	.entry_handler = syscallfuzz_entry,
	.maxactive = 64,
};

static int __init syscallfuzz_monitor_init(void)
{
	int err;

	if (syscall_symbol[0] == '\0')
		return -EINVAL;
	syscallfuzz_probe.kp.symbol_name = syscall_symbol;
	err = register_kretprobe(&syscallfuzz_probe);
	if (err)
		return err;

	pr_info("syscallfuzz_monitor loaded symbol=%s target_tgid=%d syscall_nr=%ld log_args=%d\n",
		syscall_symbol, target_tgid, syscall_nr, log_args);
	return 0;
}

static void __exit syscallfuzz_monitor_exit(void)
{
	unregister_kretprobe(&syscallfuzz_probe);
	synchronize_rcu();
	pr_info("syscallfuzz_monitor unloaded\n");
}

module_init(syscallfuzz_monitor_init);
module_exit(syscallfuzz_monitor_exit);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("SyscallFuzz");
MODULE_DESCRIPTION("Tracepoint monitor for SyscallFuzz lab syscall runs");
