FROM mcr.microsoft.com/dotnet/sdk:10.0.405-noble

ENV DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1

WORKDIR /app
COPY app/ /app/

# Fail the image build, not the trial, if the starting project doesn't compile.
RUN dotnet build src/DocumentStore/DocumentStore.csproj -c Release && rm -rf src/*/bin src/*/obj
