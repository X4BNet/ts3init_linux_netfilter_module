// SPDX-License-Identifier: GPL-2.0-only
#include <linux/module.h>
#include <linux/highmem.h>
#include "../../../src/ts3init_match.c"

static int check_header(unsigned int actual, unsigned int declared, bool nonlinear,
                        bool expected)
{
	struct sk_buff *skb = alloc_skb(actual + 32, GFP_KERNEL);
	struct xt_action_param par = { .thoff = 0 };
	struct ts3_init_checked_client_header_data checked;
	struct ts3_init_checked_server_header_data server;
	const u8 header[18] = { 'T','S','3','I','N','I','T','1',0,101,0,0,0x88,0,1,2,3,0 };
	bool result;
	if (!skb) return -ENOMEM;
	if (actual >= sizeof(struct udphdr)) {
		struct udphdr *udp = skb_put_zero(skb, sizeof(*udp));
		udp->len = htons(declared);
		if (nonlinear) {
			struct page *page = alloc_page(GFP_KERNEL);
			if (!page) { kfree_skb(skb); return -ENOMEM; }
			memcpy(page_address(page), header, sizeof(header));
			skb_fill_page_desc(skb, 0, page, 0, actual - sizeof(*udp));
			skb->len += actual - sizeof(*udp);
			skb->data_len += actual - sizeof(*udp);
			skb->truesize += PAGE_SIZE;
		} else {
			memcpy(skb_put(skb, actual - sizeof(*udp)), header, actual - sizeof(*udp));
		}
	}
	result = check_client_header(skb, &par, &checked, 0x00010203);
	/* Exercise the same truncated transport validation on the server path. */
	if (!actual && check_server_header(skb, &par, &server)) result = true;
	kfree_skb(skb);
	return result == expected ? 0 : -EINVAL;
}
static int __init parser_init(void)
{
	if (check_header(0, 0, false, false) || check_header(8, 7, false, false) ||
	    check_header(26, 27, false, false) || check_header(26, 26, false, true) ||
	    check_header(26, 26, true, true)) return -EINVAL;
	pr_info("TS3INIT_PARSER_CI_PASS truncated UDP, nonlinear header, client version\n");
	return 0;
}
static void __exit parser_exit(void) { }
module_init(parser_init);
module_exit(parser_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Production TS3 header parser regression fixtures");
