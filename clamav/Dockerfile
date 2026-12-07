# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
FROM clamav/clamav:1.4.7-debian13-slim@sha256:56c14eaafe5570279199412c08f5ad91ebcf611f858bf7ad6db681ba14193d80 AS clean
# UnRAR has a restrictive license. Exclude both the decoder and its loader.
RUN rm -f /usr/lib/libclamunrar.so* /usr/lib/libclamunrar_iface.so*

# Copy the cleaned filesystem rather than inheriting layers containing UnRAR.
FROM scratch
COPY --from=clean / /
ENV PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
ENV DEBIAN_FRONTEND=noninteractive TZ=Etc/UTC
EXPOSE 3310
HEALTHCHECK --start-period=360s CMD clamdcheck.sh
ENTRYPOINT ["/init"]
