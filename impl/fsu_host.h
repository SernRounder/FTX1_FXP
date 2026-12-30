#ifndef FSU_HOST_H
#define FSU_HOST_H

#include <stdint.h>
#include "fsx_shell_abi.h"
#include "fsx_tx.h"

typedef struct {
    const fsx_shell_host_t *shost;
    void (*cancel_icon_prefetch)(void);
    void (*on_app_list_changed)(void);
} fsu_host_hooks_t;

void    fsu_host_init(const fsu_host_hooks_t *hooks);
void    fsu_host_poll(uint32_t transport_claimed, uint32_t desktop_idle);
void    fsu_host_set_busy(int busy);
void    fsu_host_shutdown(void);
uint32_t fsu_host_transfer_active(void);
uint32_t fsu_host_bridge_busy(void);
int     fsu_bridge_ready(const fsx_tx_host_ops_t *tops);
int32_t fsu_bridge_recv(const fsx_tx_host_ops_t *tops, uint8_t *out, uint16_t *out_len);
int32_t fsu_bridge_send(const fsx_tx_host_ops_t *tops, const uint8_t *data, uint16_t len);
void    fsu_bridge_flush(const fsx_tx_host_ops_t *tops);
uint32_t fsu_bridge_drop_pending(const fsx_tx_host_ops_t *tops);
uint32_t fsu_bridge_credit_return(const fsx_tx_host_ops_t *tops);

#endif
